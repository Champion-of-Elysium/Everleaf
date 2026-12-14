from datetime import date, datetime, timedelta, timezone as dt_timezone
from unittest.mock import patch
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from .models import Session, StudyProfile, Subject, Task, LibraryItem


class WorkspaceTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="learner")
        StudyProfile.objects.create(user=self.user, purpose="Personal project", goal="Finish the book")
        self.subject = self.user.subject_set.create(name="Botany")
        self.client.force_login(self.user)

    def test_courses_and_daily_plan(self):
        response = self.client.get("/subjects/")
        self.assertContains(response, "Botany")
        day = timezone.localdate() + timedelta(days=1)
        data = {"day": day, "subject": self.subject.pk, "title": "Traversal practice", "minutes": 35}
        response = self.client.post("/tasks/save/", data, follow=True)
        self.assertContains(response, "Traversal practice")
        task = Task.objects.get(title=data["title"])
        self.client.post(f"/tasks/{task.pk}/status/", {"done": "1"})
        task.refresh_from_db()
        self.assertTrue(task.done)
        self.client.post("/tasks/save/", {**data, "id": task.pk, "minutes": 50})
        task.refresh_from_db()
        self.assertEqual(task.minutes, 50)
        self.client.post(f"/tasks/{task.pk}/delete/")
        self.assertFalse(Task.objects.filter(pk=task.pk).exists())

    def test_timer_survives_reload_and_duplicate_requests(self):
        data = {"subject": self.subject.pk}
        self.client.post("/timer/start/", data)
        self.client.post("/timer/start/", data)
        session = Session.objects.get()
        Session.objects.update(start=timezone.now() - timedelta(minutes=63))
        self.assertContains(self.client.get("/"), "Stop and save")
        self.client.post(f"/timer/{session.pk}/stop/")
        session.refresh_from_db()
        self.client.post(f"/timer/{session.pk}/stop/")
        self.assertEqual(Session.objects.get().end, session.end)
        self.assertContains(self.client.get("/subjects/"), "1h 03m")

    def test_package_sections_and_totals(self):
        page = self.client.get("/library/")
        for name in ("total", "handout", "minutes", "pages"):
            self.assertNotContains(page, f'name="{name}"')
        data = {
            "kind": "video", "format": "package", "title": "Master videos", "note": "Watch weekly",
            "items-TOTAL_FORMS": 2, "items-INITIAL_FORMS": 0,
            "items-0-name": "Introduction", "items-0-quantity": 1,
            "items-1-name": "Lecture", "items-1-quantity": 999,
        }
        self.client.post("/library/", {**data, "items-1-quantity": 10000})
        self.assertFalse(LibraryItem.objects.exists())
        self.client.post("/library/", data)
        package = LibraryItem.objects.get(total=1000)
        url = f"/library/package/{package.pk}/"
        self.assertEqual(package.items.count(), 1000)
        self.assertEqual(package.note, "Watch weekly")
        self.assertEqual(len(self.client.get(url).context["listing"]), 1)
        self.assertEqual(len(self.client.get(url, {"section": "Lecture"}).context["listing"]), 999)
        self.assertEqual(package.items.get(position=1).title, "Introduction")
        self.assertNotContains(self.client.get(url), "Assign a section")
        package.items.filter(position__in=[101, 102]).update(section="Math")
        for position, minutes in ((101, 25), (102, 45)):
            item = package.items.get(position=position)
            self.client.post(f"{url}?edit={item.pk}", {"duration_seconds_minutes": minutes})
        response = self.client.get(url, {"section": "Math"})
        self.assertEqual(len(response.context["listing"]), 2)
        self.assertContains(response, "1h 10m")
        self.assertContains(self.client.get("/"), "1h 10m")
        self.assertContains(self.client.get("/library/"), "01:10:00")
        self.client.post(url, {
            "items-TOTAL_FORMS": 1, "items-INITIAL_FORMS": 0,
            "items-0-name": self.subject.name, "items-0-quantity": 1,
            "items-0-add_to_courses": "on",
        })
        last = package.items.get(position=1001)
        self.assertEqual(last.subject, self.subject)
        self.client.post(f"/library/{package.items.get(position=100).pk}/delete/")
        package.refresh_from_db()
        self.assertEqual(package.total, 1000)
        self.assertEqual(package.items.get(position=100).duration_seconds, 1500)
        self.assertEqual(package.items.get(position=1000).pk, last.pk)
        self.client.post(f"/library/{package.pk}/delete/")
        self.assertFalse(LibraryItem.objects.exists())

    def test_library_courses_are_opt_in_and_reused_within_workspace(self):
        other = User.objects.create_user(username="other-course-owner")
        foreign = other.subject_set.create(name="Physics")
        data = {
            "kind": "video", "format": "package", "title": "Lessons",
            "items-TOTAL_FORMS": 4, "items-INITIAL_FORMS": 0,
            "items-0-name": "Physics", "items-0-quantity": 2, "items-0-add_to_courses": "on",
            "items-1-name": "PHYSICS", "items-1-quantity": 1, "items-1-add_to_courses": "on",
            "items-2-name": "Botany", "items-2-quantity": 1,
            "items-3-name": "Chapter", "items-3-quantity": 1,
        }
        self.assertEqual(self.client.post("/library/", data).status_code, 302)
        package = self.user.libraryitem_set.get(total=5)
        course = self.user.subject_set.get(name="Physics")
        self.assertNotEqual(course.pk, foreign.pk)
        self.assertEqual(package.items.filter(subject=course).count(), 3)
        self.assertEqual(package.items.filter(subject=None).count(), 2)
        self.assertEqual(self.user.subject_set.count(), 2)
        self.assertContains(self.client.get(f"/library/package/{package.pk}/"), 'name="items-0-add_to_courses"')

        item = package.items.get(position=4)
        url = f"/library/package/{package.pk}/?section=Botany&edit_item=1"
        self.assertFalse(self.client.get(url).context["group_form"]["add_to_courses"].value())
        self.client.post(url, {"name": "Botany", "quantity": 1, "add_to_courses": "on"})
        item.refresh_from_db()
        self.assertEqual(item.subject, self.subject)
        self.assertTrue(self.client.get(url).context["group_form"]["add_to_courses"].value())
        self.client.post(url, {"name": "Botany", "quantity": 1})
        item.refresh_from_db()
        self.assertIsNone(item.subject)
        self.assertTrue(self.user.subject_set.filter(pk=self.subject.pk).exists())

        item = package.items.get(position=5)
        self.client.post(f"/library/package/{package.pk}/?section=Chapter&edit_item=1", {
            "name": "Chapter", "quantity": 1, "add_to_courses": "on",
        })
        item.refresh_from_db()
        self.assertEqual(item.subject.name, "Chapter")

    def test_course_name_validation_does_not_create_partial_records(self):
        data = {
            "kind": "video", "format": "package", "title": "Lessons",
            "items-TOTAL_FORMS": 1, "items-INITIAL_FORMS": 0,
            "items-0-name": "x" * 91, "items-0-quantity": 1, "items-0-add_to_courses": "on",
        }
        self.assertContains(self.client.post("/library/", data), "Course names must be 90 characters or fewer.")
        self.assertFalse(self.user.libraryitem_set.exists())
        item = self.user.libraryitem_set.create(title="x" * 91)
        response = self.client.post(f"/library/?edit={item.pk}", {
            "kind": "video", "title": item.title, "add_to_courses": "on",
        })
        self.assertIn("add_to_courses", response.context["edit_form"].errors)
        self.assertEqual(self.user.subject_set.count(), 1)

    def test_dashboard_and_courses_measure_completed_item_duration(self):
        package = self.user.libraryitem_set.create(title="Lessons", total=4, done=True, duration_seconds=9999)
        done = package.items.create(owner=self.user, position=1, section="Botany", subject=self.subject, duration_seconds=61, done=True)
        package.items.create(owner=self.user, position=2, section="Botany", subject=self.subject, duration_seconds=3600)
        package.items.create(owner=self.user, position=3, title="Introduction", duration_seconds=5, done=True)
        package.items.create(owner=self.user, position=4, title="No duration", done=True)
        self.user.libraryitem_set.create(title="Audio", kind="audio", subject=self.subject, duration_seconds=30, done=True)
        other = User.objects.create_user(username="other-progress-owner")
        other.libraryitem_set.create(title="Private", duration_seconds=9999, done=True)
        empty_course = self.user.subject_set.create(name="Empty")

        response = self.client.get("/")
        self.assertEqual(response.context["library_progress"], {"overall_seconds": 3696, "progressed_seconds": 96})
        overview = response.context["packages"][0]
        self.assertEqual((overview.overall_seconds, overview.progressed_seconds), (3666, 66))
        self.assertEqual(len(overview.groups), 3)
        self.assertContains(response, "01:01:06 / 00:01:06")
        self.assertContains(response, "01:01:01 / 00:01:01")
        self.assertNotContains(response, "Private")
        courses = {course.pk: course for course, studied in self.client.get("/subjects/").context["rows"]}
        self.assertEqual((courses[self.subject.pk].overall_seconds, courses[self.subject.pk].progressed_seconds), (3691, 91))
        self.assertEqual((courses[empty_course.pk].overall_seconds, courses[empty_course.pk].progressed_seconds), (0, 0))
        self.client.post(f"/library/package/{package.pk}/", {"action": "completion", "item": done.pk})
        self.assertEqual(self.client.get("/").context["library_progress"]["progressed_seconds"], 35)
        self.assertContains(self.client.get("/subjects/"), "01:01:31 / 00:00:30")

    def test_package_metadata_only_updates_title_and_notes(self):
        package = LibraryItem.objects.create(owner=self.user, title="Course", total=2, subject=self.subject)
        url = f"/library/?edit={package.pk}"
        form = self.client.get(url).context["edit_form"]
        self.assertEqual(list(form.fields), ["title", "note"])
        self.client.post(url, {
            "title": "New title", "note": "New notes", "kind": "book",
            "section": "New section", "pages": 10, "subject": "", "total": 50,
        })
        package.refresh_from_db()
        self.assertEqual((package.title, package.note), ("New title", "New notes"))
        self.assertEqual((package.kind, package.total, package.subject), ("video", 2, self.subject))
        self.assertEqual(package.section, "")
        self.assertIsNone(package.pages)

    def test_package_tabs_number_each_section_independently(self):
        data = {
            "kind": "video", "format": "package", "title": "Lectures",
            "items-TOTAL_FORMS": 2, "items-INITIAL_FORMS": 0,
            "items-0-name": "First course", "items-0-quantity": 35,
            "items-1-name": "Second course", "items-1-quantity": 3,
        }
        self.client.post("/library/", data)
        package = LibraryItem.objects.get(total=38)
        url = f"/library/package/{package.pk}/"
        response = self.client.get(url)
        self.assertEqual(response.context["selected"], "First course")
        self.assertEqual([item.display_number for item in response.context["listing"]], list(range(1, 36)))
        self.assertNotContains(response, 'class="library-pages"')
        self.assertNotContains(response, "All ·")
        self.assertContains(response, '<span class="pill">Video</span>')
        response = self.client.get(url, {"section": "First course", "page": 2})
        self.assertEqual([item.display_number for item in response.context["listing"]], list(range(1, 36)))
        item = package.items.get(position=37)
        item.title, item.duration_seconds = "Metadata title", 1500
        item.save()
        response = self.client.get(url, {"section": "Second course"})
        self.assertEqual([entry.display_number for entry in response.context["listing"]], [1, 2, 3])
        self.assertContains(response, f'<span class="material-number" id="title-{item.pk}">2</span>')
        self.assertContains(response, '<span class="pill duration-tag" dir="ltr">00:25:00</span>')
        self.assertNotContains(response, "Metadata title")
        self.assertNotContains(response, f'for="done-{item.pk}"')
        modal = self.client.get(url, {"section": "Second course", "edit": item.pk})
        self.assertEqual(modal.context["edit_form"].instance.display_number, 2)
        first = package.items.get(position=36)
        self.client.post(f"/library/{first.pk}/delete/")
        response = self.client.get(url, {"section": "Second course"})
        self.assertEqual([entry.display_number for entry in response.context["listing"]], [1, 2])
        response = self.client.post(url, {
            "items-TOTAL_FORMS": 1, "items-INITIAL_FORMS": 0,
            "items-0-name": "Second course", "items-0-quantity": 2,
        }, follow=True)
        self.assertEqual(response.context["selected"], "Second course")
        self.assertEqual([entry.display_number for entry in response.context["listing"]], [1, 2, 3, 4])
        response = self.client.get(url, {"section": "Missing section"})
        self.assertEqual(response.context["selected"], "First course")

    def test_course_can_be_replaced_with_section_and_cleared(self):
        item = LibraryItem.objects.create(owner=self.user, title="Lesson", subject=self.subject)
        url = f"/library/?edit={item.pk}"
        data = {"kind": "video", "title": "Lesson", "duration_seconds_minutes": 15}
        self.client.post(url, {**data, "section": "  botany  ", "add_to_courses": "on"})
        item.refresh_from_db()
        self.assertEqual((item.subject, item.section), (self.subject, "Botany"))
        self.assertContains(self.client.get(url), 'value="Botany"')
        self.assertNotIn("subject", self.client.get(url).context["edit_form"].fields)
        self.client.post(url, {**data, "section": "Chapter one"})
        item.refresh_from_db()
        self.assertEqual(item.section, "Chapter one")
        self.assertIsNone(item.subject)
        self.assertEqual(self.client.get(url).context["video_totals"], [("Chapter one", "15m")])
        self.client.post(url, {**data, "section": ""})
        item.refresh_from_db()
        self.assertEqual(item.section, "")
        self.assertIsNone(item.subject)
        other = User.objects.create_user(username="other-course-owner")
        foreign = other.subject_set.create(name="Private course")
        self.client.post(url, {**data, "section": foreign.name, "subject": foreign.pk})
        item.refresh_from_db()
        self.assertEqual(item.section, foreign.name)
        self.assertIsNone(item.subject)

    def test_library_completion_persists_and_is_owned(self):
        package = LibraryItem.objects.create(owner=self.user, title="Course", total=1)
        item = LibraryItem.objects.create(owner=self.user, package=package, position=1)
        url = f"/library/package/{package.pk}/?section="
        self.client = Client(enforce_csrf_checks=True)
        self.client.force_login(self.user)
        self.client.get(url)
        data = {
            "action": "completion", "item": item.pk, "done": "1",
            "csrfmiddlewaretoken": self.client.cookies["csrftoken"].value,
        }
        for _ in range(2):
            response = self.client.post(url, data, HTTP_ACCEPT="application/json")
            self.assertEqual(response.json(), {"done": True})
        item.refresh_from_db()
        self.assertTrue(item.done)
        self.assertContains(self.client.get(url), f'id="done-{item.pk}" aria-labelledby="title-{item.pk}" checked')
        self.assertRedirects(self.client.post(url, {**data, "done": ""}), url)
        item.refresh_from_db()
        self.assertFalse(item.done)
        self.assertEqual(self.client.post("/library/", data).status_code, 404)
        other = User.objects.create_user(username="other-reader")
        StudyProfile.objects.create(user=other, purpose="Read", goal="Study")
        self.client.force_login(other)
        self.assertEqual(self.client.post(url, data).status_code, 404)
        self.assertEqual(self.client.post("/library/", {**data, "item": package.pk}).status_code, 404)
        item.refresh_from_db()
        self.assertFalse(item.done)

    def test_video_totals_follow_item_sections_courses_and_titles(self):
        package = LibraryItem.objects.create(owner=self.user, title="Lectures", total=6)
        for position, metadata in enumerate([
            {"section": "Data Structures", "duration_seconds": 180},
            {"section": "Data Structures", "subject": self.subject, "duration_seconds": 42},
            {"section": "Logic Circuits", "duration_seconds": 60},
            {"subject": self.subject, "duration_seconds": 61},
            {"title": "Introduction", "duration_seconds": 5},
            {"section": "No duration"},
        ], start=1):
            LibraryItem.objects.create(owner=self.user, package=package, position=position, **metadata)
        LibraryItem.objects.create(owner=self.user, title="Audio", kind="audio", duration_seconds=999)
        other = User.objects.create_user(username="private-totals")
        LibraryItem.objects.create(owner=other, section="Data Structures", duration_seconds=999)
        expected = {"Data Structures": "3m 42s", "Logic Circuits": "1m", "Botany": "1m 1s", "Introduction": "5s"}
        for url in (f"/library/package/{package.pk}/?section=Data+Structures", "/library/"):
            response = self.client.get(url)
            self.assertEqual(dict(response.context["video_totals"]), expected)
            self.assertContains(response, "Video time by item")
            self.assertNotContains(response, "No course")

    def test_library_duration_preserves_seconds_and_validates_time_parts(self):
        package = LibraryItem.objects.create(owner=self.user, title="Lectures", total=2)
        item = LibraryItem.objects.create(owner=self.user, package=package, position=1, subject=self.subject)
        LibraryItem.objects.create(owner=self.user, package=package, position=2, subject=self.subject, duration_seconds=59)
        url = f"/library/package/{package.pk}/?edit={item.pk}"
        data = {"duration_seconds_hours": 1, "duration_seconds_minutes": 2, "duration_seconds_seconds": 3}
        self.assertEqual(self.client.post(url, data).status_code, 302)
        item.refresh_from_db()
        self.assertEqual(item.duration_seconds, 3723)
        response = self.client.get(url)
        self.assertContains(response, 'name="duration_seconds_hours" value="1"')
        self.assertContains(response, 'name="duration_seconds_minutes" value="2"')
        self.assertContains(response, 'name="duration_seconds_seconds" value="3"')
        self.assertContains(response, "01:02:03")
        self.assertEqual(response.context["total_time"], "1h 03m 2s")
        self.assertEqual(response.context["video_totals"], [("Botany", "1h 03m 2s")])
        self.assertContains(self.client.get("/"), "1h 03m 2s")
        self.assertContains(self.client.get("/library/"), "01:03:02")
        for invalid in (
            {"duration_seconds_minutes": 60}, {"duration_seconds_seconds": 60},
            {"duration_seconds_hours": -1}, {"duration_seconds_seconds": "1.5"},
            {"duration_seconds_hours": 0},
        ):
            response = self.client.post(url, invalid)
            self.assertIn("duration_seconds", response.context["edit_form"].errors)
            item.refresh_from_db()
            self.assertEqual(item.duration_seconds, 3723)
        self.client.post(url, {"duration_seconds_hours": 27, "duration_seconds_seconds": 5})
        item.refresh_from_db()
        self.assertEqual(item.duration_seconds, 97205)
        self.assertContains(self.client.get(url), "27:00:05")
        self.client.post(url, {"duration_seconds_seconds": "۵"})
        item.refresh_from_db()
        self.assertEqual(item.duration_seconds, 5)
        self.client.post(url, {"duration_seconds_hours": "", "duration_seconds_minutes": "", "duration_seconds_seconds": ""})
        item.refresh_from_db()
        self.assertIsNone(item.duration_seconds)

    @override_settings(STORAGES={"default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
                               "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}})
    def test_material_metadata_and_private_handouts(self):
        self.client.post("/library/", {"kind": "book", "format": "single", "title": "Trees", "pages": 120})
        book = LibraryItem.objects.get()
        self.assertIsNone(book.pages)
        edit = f"/library/?edit={book.pk}"
        modal = self.client.get(edit)
        self.assertContains(modal, '<dialog id="material-dialog"')
        self.assertContains(modal, 'value="Trees"')
        self.assertContains(modal, 'value="book" selected')
        self.assertNotContains(modal, "This field is required.")
        self.client.post(edit, {"title": "Trees", "kind": "book", "pages": 120})
        self.assertContains(self.client.get("/library/"), "120 pages")
        self.client.post("/library/", {
            "kind": "video", "format": "package", "title": "Course",
            "items-TOTAL_FORMS": 1, "items-INITIAL_FORMS": 0,
            "items-0-name": "Intro", "items-0-quantity": 2,
        })
        item = LibraryItem.objects.get(position=1)
        item.title = "Existing title"
        item.subject = self.subject
        item.save()
        url = f"/library/package/{item.package_id}/?edit={item.pk}"
        form = self.client.get(url).context["edit_form"]
        self.assertNotIn("title", form.fields)
        self.assertNotIn("section", form.fields)
        upload = SimpleUploadedFile("lecture.pdf", b"private handout")
        data = {"title": "Lesson", "section": "Plants", "duration_seconds_minutes": 42, "note": "Review", "handout": upload, "add_to_courses": "on"}
        self.assertEqual(self.client.post(url, data).status_code, 302)
        item.refresh_from_db()
        self.assertEqual((item.title, item.duration_seconds, item.note, item.section), ("Existing title", 2520, "Review", "Intro"))
        self.assertEqual(item.subject, self.subject)
        self.assertContains(self.client.get(url), "lecture.pdf")
        download = f"/library/{item.pk}/handout/"
        self.assertEqual(b"".join(self.client.get(download).streaming_content), b"private handout")
        other = User.objects.create_user(username="visitor")
        StudyProfile.objects.create(user=other, purpose="Study", goal="Read")
        self.client.force_login(other)
        self.assertEqual(self.client.get(download).status_code, 404)
        self.assertEqual(self.client.post(url, {"title": "Changed"}).status_code, 404)
        self.client.force_login(self.user)
        self.client.post(url, {"title": "Lesson", "remove_file": "on"})
        self.assertEqual(self.client.get(download).status_code, 404)

    @patch("planner.translation.translate_phrase")
    def test_saved_text_follows_language_without_replacing_originals(self, translate):
        translate.side_effect = lambda text, pair: f"{pair}({text})"
        self.subject.focus = "Plant biology"
        self.subject.save()
        Task.objects.create(subject=self.subject, title="Read chapter", minutes=10, day=timezone.localdate())
        LibraryItem.objects.create(owner=self.user, subject=self.subject, title="Training 2", duration_seconds=900)
        self.client.post("/language/", {"language": "fa", "next": "/"})
        page = self.client.get("/")
        self.assertContains(page, ">en_fa(Botany)</option>")
        self.assertContains(page, "en_fa(Read chapter)")
        self.assertContains(page, 'data-title="Read chapter"')
        self.assertContains(page, "en_fa(Finish the book)")
        self.assertContains(self.client.get("/library/"), "en_fa(Training) 2")
        self.assertContains(self.client.get("/subjects/"), "en_fa(Plant biology)")
        setup = self.client.get("/setup/")
        self.assertContains(setup, 'value="Botany"')
        self.assertContains(setup, "en_fa(Botany)")
        self.subject.focus = "گیاهان"
        self.subject.save()
        self.client.post("/language/", {"language": "en", "next": "/"})
        self.assertContains(self.client.get("/subjects/"), "fa_en(گیاهان)")
        self.assertContains(self.client.get("/"), ">Botany</option>")
        self.assertEqual(Task.objects.get().title, "Read chapter")

    def test_language_switch_and_shamsi_task_dates(self):
        day_url = "/?day=2025-03-21"
        response = self.client.post("/language/", {"language": "fa", "next": day_url}, follow=True)
        self.assertContains(response, 'lang="fa" dir="rtl"')
        self.assertContains(response, 'value="۱۴۰۴/۰۱/۰۱"')
        self.assertContains(response, "افزودن کار")
        self.assertContains(self.client.get("/subjects/"), "Botany")
        self.assertContains(self.client.get("/library/"), "کتابخانه")

        task = {"title": "تمرین", "minutes": 30, "subject": self.subject.pk, "shamsi_day": "۱۴۰۳/۱۲/۳۰"}
        self.client.post("/tasks/save/", task)
        saved = Task.objects.get(title=task["title"])
        self.assertEqual(saved.day, date(2025, 3, 20))
        self.client.post("/tasks/save/", {**task, "id": saved.pk, "shamsi_day": "1404/1/1"})
        response = self.client.get("/", {"shamsi_day": "۱۴۰۴/۱/۱"}, follow=True)
        self.assertContains(response, task["title"])
        self.assertEqual(response.context["day"], date(2025, 3, 21))
        response = self.client.post("/tasks/save/", {**task, "shamsi_day": "۱۴۰۴/۱۲/۳۰"})
        self.assertContains(response, "تاریخ شمسی معتبری", status_code=400)
        self.assertEqual(Task.objects.filter(title=task["title"]).count(), 1)

        start = datetime(2025, 3, 20, 21, 0, tzinfo=dt_timezone.utc)
        self.user.session_set.create(subject=self.subject, start=start, end=start + timedelta(minutes=5))
        self.assertContains(self.client.get(day_url), "۱ فروردین ۱۴۰۴، ۰۰:۳۰")
        response = self.client.post("/language/", {"language": "en", "next": day_url}, follow=True)
        self.assertContains(response, 'lang="en" dir="ltr"')
        self.assertContains(response, 'value="2025-03-21"')
        self.assertContains(response, task["title"])

    def test_workspace_isolation_and_independent_timers(self):
        other = User.objects.create_user(username="second")
        StudyProfile.objects.create(user=other, purpose="Reading", goal="A chapter a day")
        course = other.subject_set.create(name="Private course")
        task = Task.objects.create(subject=course, title="Private task", day=timezone.localdate(), minutes=30)
        video = LibraryItem.objects.create(owner=other, subject=course, title="Private video", duration_seconds=3000)
        running = other.session_set.create(subject=course, start=timezone.now())
        for path in ["/", "/subjects/", "/library/", "/setup/"]:
            page = self.client.get(path)
            self.assertNotContains(page, "Private course")
            self.assertNotContains(page, "Private task")
            self.assertNotContains(page, "Private video")
        self.assertEqual(self.client.post(f"/tasks/{task.pk}/delete/").status_code, 404)
        self.assertEqual(self.client.post(f"/library/{video.pk}/delete/").status_code, 404)
        self.assertEqual(self.client.post("/timer/start/", {"subject": course.pk}).status_code, 404)
        self.client.post(f"/timer/{running.pk}/stop/")
        self.client.post("/timer/start/", {"subject": self.subject.pk})
        self.assertEqual(Session.objects.filter(end=None).count(), 2)
        data = {"subject": course.pk, "title": "Test", "minutes": 10, "day": timezone.localdate()}
        self.assertEqual(self.client.post("/tasks/save/", data).status_code, 400)
        own = LibraryItem.objects.create(owner=self.user, title="Personal video")
        self.client.post(f"/library/?edit={own.pk}", {**data, "kind": "video"})
        own.refresh_from_db()
        self.assertIsNone(own.subject_id)
        self.assertEqual(Task.objects.count(), 1)
        self.assertEqual(LibraryItem.objects.count(), 2)


class LibraryDurationMigrationTests(TransactionTestCase):
    def test_existing_minutes_are_converted_without_losing_values(self):
        previous = [("planner", "0008_libraryitem_done")]
        latest = [("planner", "0010_libraryitem_completed_at")]
        executor = MigrationExecutor(connection)
        executor.migrate(previous)
        self.addCleanup(lambda: MigrationExecutor(connection).migrate(latest))
        old_apps = executor.loader.project_state(previous).apps
        owner = old_apps.get_model("auth", "User").objects.create(username="duration-migration")
        old_items = old_apps.get_model("planner", "LibraryItem")
        for title, minutes in (("Short", 90), ("Long", 2147483647), ("Unset", None)):
            old_items.objects.create(owner_id=owner.pk, title=title, minutes=minutes)
        executor = MigrationExecutor(connection)
        executor.migrate(latest)
        self.assertEqual(dict(LibraryItem.objects.values_list("title", "duration_seconds")), {
            "Short": 5400, "Long": 128849018820, "Unset": None,
        })


class AccountTests(TestCase):
    def test_registration_setup_and_sign_in(self):
        self.assertFalse(Subject.objects.exists())
        self.assertRedirects(self.client.get("/"), "/login/?next=/")
        self.assertContains(self.client.get("/register/"), "Create an account")
        password = "Books!4821summer"
        credentials = {"username": "student", "password1": password, "password2": password}
        self.assertRedirects(self.client.post("/register/", credentials), "/setup/")
        for path in ["/", "/subjects/", "/library/"]:
            self.assertRedirects(self.client.get(path), "/setup/")
        self.assertRedirects(self.client.post("/tasks/save/"), "/setup/")
        data = {
            "purpose": "Learn to draw", "goal": "Finish a sketchbook",
            "courses-TOTAL_FORMS": "2", "courses-INITIAL_FORMS": "0",
            "courses-0-name": "Sketching", "courses-0-focus": "Shading",
            "courses-1-name": "Sketching",
        }
        self.assertContains(self.client.post("/setup/", data), "different name")
        self.assertFalse(StudyProfile.objects.exists())
        data["courses-1-name"] = "Perspective"
        self.assertRedirects(self.client.post("/setup/", data), "/")
        self.assertEqual(Subject.objects.count(), 2)
        self.assertContains(self.client.get("/"), data["goal"])
        self.assertContains(self.client.get("/subjects/"), "Shading")
        self.client.post("/logout/")
        self.assertRedirects(self.client.get("/library/"), "/login/?next=/library/")
        self.assertRedirects(self.client.post("/login/", {"username": "student", "password": password}), "/")
        data.update({"courses-INITIAL_FORMS": "2", "goal": "New goal", "courses-1-DELETE": "on"})
        for i, pk in enumerate(Subject.objects.order_by("pk").values_list("pk", flat=True)):
            data[f"courses-{i}-id"] = pk
        self.assertRedirects(self.client.post("/setup/", data), "/")
        self.assertContains(self.client.get("/"), "New goal")
        self.assertEqual(Subject.objects.count(), 1)

