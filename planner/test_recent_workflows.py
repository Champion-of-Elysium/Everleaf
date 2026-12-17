from datetime import datetime, time, timedelta
from unittest.mock import patch
from urllib.parse import urlencode

from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.utils import timezone

from .models import LibraryItem, Session, StudyProfile, Task


class RecentWorkflowTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="workflow-learner")
        StudyProfile.objects.create(user=self.user, purpose="Learn", goal="Finish")
        self.course = self.user.subject_set.create(name="Botany")
        self.client.force_login(self.user)

    def completed_item(self, **kwargs):
        return self.user.libraryitem_set.create(
            subject=self.course, done=True, duration_seconds=3600, **kwargs,
        )

    def test_missing_completion_date_saves_and_reopens_course(self):
        item = self.completed_item(title="First lesson")
        day = timezone.localdate() - timedelta(days=3)
        self.client = Client(enforce_csrf_checks=True)
        self.client.force_login(self.user)
        response = self.client.get("/subjects/")
        self.assertContains(response, f'data-item="{item.pk}"')
        response = self.client.post("/subjects/", {
            "item": item.pk, "completion_date": day.isoformat(),
            "csrfmiddlewaretoken": self.client.cookies["csrftoken"].value,
        }, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.redirect_chain[0][0], f"/subjects/?course={self.course.pk}#course-details-{self.course.pk}")
        item.refresh_from_db()
        self.assertEqual(timezone.localdate(item.completed_at), day)
        self.assertTrue(item.done)
        self.assertEqual(item.duration_seconds, 3600)
        self.assertNotContains(response, f'data-item="{item.pk}"')
        self.assertNotContains(response, "Completion date not recorded")
        course = response.context["rows"][0][0]
        self.assertTrue(course.expanded)
        self.assertEqual(course.completed_items[0].completion_day, day)

    def test_completion_date_validation_keeps_the_modal_open(self):
        item = self.completed_item(title="Lesson")
        for value in ("", "not-a-date", "2026-02-30", (timezone.localdate() + timedelta(days=1)).isoformat()):
            with self.subTest(value=value):
                response = self.client.post("/subjects/", {"item": item.pk, "completion_date": value})
                self.assertEqual(response.status_code, 200)
                self.assertIn("completion_date", response.context["date_form"].errors)
                self.assertContains(response, 'aria-labelledby="completion-date-heading" data-open')
                self.assertContains(response, f'name="item" value="{item.pk}"')
                self.assertTrue(response.context["rows"][0][0].expanded)
                item.refresh_from_db()
                self.assertIsNone(item.completed_at)

    def test_completion_date_is_owned_and_does_not_overwrite_existing_dates(self):
        other = User.objects.create_user(username="foreign-date-owner")
        course = other.subject_set.create(name="Foreign")
        foreign = other.libraryitem_set.create(subject=course, done=True)
        incomplete = self.user.libraryitem_set.create(subject=self.course)
        original = timezone.now() - timedelta(days=7)
        saved = self.completed_item(completed_at=original)
        data = {"completion_date": timezone.localdate().isoformat()}
        for item_id in ("", "bad", foreign.pk, incomplete.pk):
            self.assertEqual(self.client.post("/subjects/", {**data, "item": item_id}).status_code, 404)
        self.assertEqual(self.client.post("/subjects/", {**data, "item": saved.pk}).status_code, 302)
        saved.refresh_from_db()
        foreign.refresh_from_db()
        self.assertEqual(saved.completed_at, original)
        self.assertIsNone(foreign.completed_at)
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.user)
        self.assertEqual(csrf_client.post("/subjects/", {**data, "item": saved.pk}).status_code, 403)

    def test_completion_toggle_records_preserves_and_clears_date(self):
        item = self.user.libraryitem_set.create(subject=self.course, title="Lesson")
        data = {"action": "completion", "item": item.pk, "done": "1", "playback_speed": "1"}
        first = timezone.make_aware(datetime.combine(timezone.localdate(), time(8)))
        with patch("planner.library.timezone.now", return_value=first):
            self.client.post("/library/", data)
        with patch("planner.library.timezone.now", return_value=first + timedelta(hours=1)):
            self.client.post("/library/", data)
        item.refresh_from_db()
        self.assertEqual(item.completed_at, first)
        self.client.post("/library/", {**data, "done": "0"})
        item.refresh_from_db()
        self.assertFalse(item.done)
        self.assertIsNone(item.completed_at)

    def test_course_summary_contains_saved_focus_sessions_tasks_and_original_title(self):
        item = self.completed_item(title="عنوان اصلی")
        task = Task.objects.create(subject=self.course, title="Read leaves", day=timezone.localdate(), minutes=30)
        start = timezone.now() - timedelta(minutes=10)
        session = self.user.session_set.create(subject=self.course, start=start)
        with patch("planner.views.timezone.now", return_value=start + timedelta(minutes=10)):
            self.client.post(f"/timer/{session.pk}/stop/")
        session.refresh_from_db()
        self.assertEqual(session.seconds, 600)
        self.client.post(f"/timer/{session.pk}/stop/")
        session.refresh_from_db()
        self.assertEqual(session.seconds, 600)
        with patch("planner.translation.translate_phrase", return_value="Oh, sorry"):
            response = self.client.get("/subjects/")
        self.assertContains(response, item.title)
        self.assertNotContains(response, "Oh, sorry")
        self.assertEqual(len(response.context["rows"]), 1)
        course, studied = response.context["rows"][0]
        self.assertEqual(studied, "10m")
        self.assertEqual(course.focus_sessions, [(session, "10m")])
        self.assertEqual(course.tasks, [task])
        self.assertEqual((course.overall_seconds, course.progressed_seconds), (3600, 3600))

    def package(self):
        package = self.user.libraryitem_set.create(title="Lectures", total=4)
        for position, section in enumerate(("Botany", "Other", "Botany", "Botany"), 1):
            package.items.create(
                owner=self.user, position=position, section=section,
                subject=self.course if section == "Botany" else None,
                duration_seconds=position * 60, note=f"Note {position}",
                done=position == 1,
            )
        return package

    def edit_url(self, package, section="Botany"):
        return f"/library/package/{package.pk}/?" + urlencode({"section": section, "edit_item": 1})

    def test_group_rename_growth_and_shrink_preserve_remaining_metadata(self):
        package = self.package()
        original = list(package.items.order_by("position"))
        sibling = self.user.libraryitem_set.create(title="Separate", total=1)
        sibling_item = sibling.items.create(owner=self.user, position=1, section="Botany", subject=self.course)
        response = self.client.post(self.edit_url(package), {"name": "Plant Science", "quantity": 5, "add_to_courses": "on"}, follow=True)
        self.assertEqual(response.status_code, 200)
        self.course.refresh_from_db()
        sibling_item.refresh_from_db()
        package.refresh_from_db()
        self.assertEqual(self.course.name, "Plant Science")
        self.assertEqual(sibling_item.section, "Plant Science")
        self.assertEqual(package.total, 6)
        self.assertEqual(package.items.filter(subject=self.course).count(), 5)
        original[0].refresh_from_db()
        self.assertEqual((original[0].duration_seconds, original[0].note, original[0].done), (60, "Note 1", True))
        response = self.client.post(self.edit_url(package, "Plant Science"), {"name": "Plant Science", "quantity": 1, "add_to_courses": "on"}, follow=True)
        self.assertEqual(response.status_code, 200)
        package.refresh_from_db()
        self.assertEqual(package.total, 2)
        self.assertEqual(list(package.items.order_by("position").values_list("pk", "position")), [(original[0].pk, 1), (original[1].pk, 2)])
        self.assertEqual(package.items.get(pk=original[0].pk).duration_seconds, 60)

    def test_group_validation_is_atomic_and_metadata_editor_preserves_course(self):
        package = self.package()
        self.user.subject_set.create(name="Chemistry")
        for data in (
            {"name": "Other", "quantity": 3, "add_to_courses": "on"},
            {"name": "Chemistry", "quantity": 3, "add_to_courses": "on"},
            {"name": "x" * 91, "quantity": 3, "add_to_courses": "on"},
            {"name": "Botany", "quantity": 10000, "add_to_courses": "on"},
            {"name": "Botany", "quantity": 0},
        ):
            response = self.client.post(self.edit_url(package), data)
            self.assertTrue(response.context["group_form"].errors)
            self.course.refresh_from_db()
            self.assertEqual(self.course.name, "Botany")
            self.assertEqual(package.items.count(), 4)
        item = package.items.get(position=1)
        url = f"/library/package/{package.pk}/?edit={item.pk}"
        self.assertNotIn("add_to_courses", self.client.get(url).context["edit_form"].fields)
        self.client.post(url, {"duration_seconds_minutes": 12, "playback_speed": "1"})
        item.refresh_from_db()
        self.assertEqual((item.subject_id, item.duration_seconds), (self.course.pk, 720))

    def test_three_dot_package_editor_and_selected_group_modal(self):
        package = self.package()
        response = self.client.get("/library/")
        self.assertContains(response, f'class="material-options" href="/library/?&amp;edit={package.pk}"')
        self.assertNotContains(response, ">Edit package</a>")
        response = self.client.get(f"/library/?edit={package.pk}")
        self.assertEqual(list(response.context["edit_form"].fields), ["title", "note"])
        response = self.client.get(self.edit_url(package))
        self.assertEqual(response.context["group_form"].initial, {"name": "Botany", "quantity": 3, "add_to_courses": True})
        other = User.objects.create_user(username="package-outsider")
        StudyProfile.objects.create(user=other, purpose="Learn", goal="Finish")
        self.client.force_login(other)
        self.assertEqual(self.client.post(self.edit_url(package), {"name": "Stolen", "quantity": 1}).status_code, 404)
