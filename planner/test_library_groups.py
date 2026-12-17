from datetime import datetime, time, timedelta
from importlib import import_module
import re
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from django.apps import apps
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import TestCase
from django.utils import timezone

from .models import LibraryGroup, LibraryItem, StudyProfile


class LibraryGroupTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="groups")
        StudyProfile.objects.create(user=self.user, purpose="Learn", goal="Finish")
        self.client.force_login(self.user)
        self.package = self.user.libraryitem_set.create(title="Lectures", total=3)
        self.first = self.package.items.create(owner=self.user, section="Trees", position=1, duration_seconds=60)
        self.second = self.package.items.create(owner=self.user, section="Trees", position=2, duration_seconds=120)
        self.third = self.package.items.create(owner=self.user, section="Leaves", position=3, duration_seconds=90)
        self.url = f"/library/package/{self.package.pk}/?section=Trees"

    def assert_item_order(self, response, items):
        rendered_ids = re.findall(r'id="done-(\d+)"', response.content.decode())
        self.assertEqual(rendered_ids, [str(item.pk) for item in items])

    def test_grouping_editing_and_removal_preserve_item_order(self):
        third = self.package.items.create(owner=self.user, section="Trees", position=4)
        fourth = self.package.items.create(owner=self.user, section="Trees", position=5)
        ordered = [self.first, self.second, third, fourth]
        positions = [item.position for item in ordered]
        response = self.client.post(self.url + "&group=new", {
            "name": "Middle", "members": [self.second.pk, third.pk],
        }, follow=True)
        self.assert_item_order(response, ordered)
        group = LibraryGroup.objects.get()
        self.assertEqual([block["group"] for block in response.context["listing_blocks"]], [None, group, None])
        response = self.client.post(self.url + f"&group={group.pk}", {
            "name": "Separated", "note": "Shared only once", "members": [self.first.pk, third.pk],
        }, follow=True)
        self.assert_item_order(response, ordered)
        self.assertContains(response, "Continued", count=1)
        self.assertContains(response, "Shared only once", count=1)
        for item, position in zip(ordered, positions):
            item.refresh_from_db()
            self.assertEqual(item.position, position)
        response = self.client.post(self.url + f"&group={group.pk}", {"action": "delete_group"}, follow=True)
        self.assert_item_order(response, ordered)
        self.assertNotContains(response, 'class="library-group"')

    def test_groups_follow_item_order_instead_of_creation_order(self):
        last = LibraryGroup.objects.create(owner=self.user, package=self.package, section="Trees", name="Last")
        first = LibraryGroup.objects.create(owner=self.user, package=self.package, section="Trees", name="First")
        self.package.items.filter(pk=self.first.pk).update(group=first)
        self.package.items.filter(pk=self.second.pk).update(group=last)
        response = self.client.get(self.url)
        self.assert_item_order(response, [self.first, self.second])
        self.assertEqual([block["group"] for block in response.context["listing_blocks"]], [first, last])

    def test_empty_groups_remain_editable_after_items(self):
        group = LibraryGroup.objects.create(owner=self.user, package=self.package, section="Trees", name="Empty")
        response = self.client.get(self.url)
        self.assert_item_order(response, [self.first, self.second])
        self.assertEqual(response.context["listing_blocks"][-1]["group"], group)
        self.assertContains(response, "No items selected. Edit this group to add items.")
        self.assertContains(response, f"&amp;group={group.pk}")

    def test_legacy_library_groups_preserve_newest_first_order(self):
        old = self.user.libraryitem_set.create(title="Older")
        new = self.user.libraryitem_set.create(title="Newer")
        group = LibraryGroup.objects.create(owner=self.user, name="Legacy")
        self.user.libraryitem_set.filter(pk=new.pk).update(group=group)
        self.assert_item_order(self.client.get("/library/"), [new, old, self.package])

    def test_create_edit_move_and_remove_group_keeps_items(self):
        response = self.client.post(self.url + "&group=new", {
            "name": "Basics", "note": "Shared notes", "members": [self.first.pk, self.second.pk],
        }, follow=True)
        self.assertContains(response, "Shared notes")
        group = LibraryGroup.objects.get()
        self.assertEqual(group.items.count(), 2)
        self.assertEqual(len(response.context["named_groups"][0].listing), 2)
        response = self.client.get(self.url + f"&group={group.pk}")
        self.assertContains(response, "Item 1")
        self.assertContains(response, "Item 2")
        self.client.post(self.url + f"&group={group.pk}", {
            "name": "Renamed", "note": "Updated notes", "members": [self.second.pk],
        })
        self.first.refresh_from_db()
        self.assertIsNone(self.first.group_id)
        group.refresh_from_db()
        self.assertEqual(group.name, "Renamed")
        self.client.post(self.url + "&group=new", {"name": "Next", "members": [self.second.pk]})
        self.assertEqual(group.items.count(), 0)
        newer = LibraryGroup.objects.get(name="Next")
        self.client.post(self.url + f"&group={newer.pk}", {"action": "delete_group"})
        self.second.refresh_from_db()
        self.assertIsNone(self.second.group_id)
        self.assertEqual(self.second.duration_seconds, 120)

    def test_group_scope_rejects_other_sections_packages_and_users(self):
        foreign = User.objects.create_user(username="other").libraryitem_set.create(title="Private")
        standalone = self.user.libraryitem_set.create(title="Standalone")
        for item in (self.third, foreign, standalone, self.package):
            with self.subTest(item=item.pk):
                response = self.client.post(self.url + "&group=new", {"name": "Invalid", "members": [item.pk]})
                self.assertIn("members", response.context["notes_group_form"].errors)
        self.assertEqual(LibraryGroup.objects.count(), 0)
        group = LibraryGroup.objects.create(owner=foreign.owner, name="Private")
        self.assertEqual(self.client.get(f"/library/?group={group.pk}").status_code, 404)
        self.assertEqual(self.client.get(f"/library/groups/{group.pk}/handout/").status_code, 404)

    def test_add_group_is_only_available_inside_packages(self):
        self.assertNotContains(self.client.get("/library/"), "group=new")
        self.assertContains(self.client.get(self.url), "group=new")
        self.assertEqual(self.client.get("/library/?group=new").status_code, 404)
        response = self.client.post("/library/?group=new", {"name": "Not allowed"})
        self.assertEqual(response.status_code, 404)
        self.assertFalse(LibraryGroup.objects.exists())

    def test_package_group_and_private_upload(self):
        item = self.first
        with TemporaryDirectory() as media, self.settings(MEDIA_ROOT=media):
            response = self.client.post(self.url + "&group=new", {
                "name": "Reading", "note": "Remember this", "members": [item.pk],
                "handout": SimpleUploadedFile("notes.txt", b"handwritten notes"),
            }, follow=True)
            self.assertContains(response, "Remember this")
            group = LibraryGroup.objects.get()
            self.assertEqual(group.package_id, self.package.pk)
            response = self.client.get(f"/library/groups/{group.pk}/handout/")
            self.assertEqual(b"".join(response.streaming_content), b"handwritten notes")
            response.close()
            response = self.client.get(self.url + f"&group={group.pk}")
            self.assertContains(response, "Remove handout")
            self.client.post(self.url + f"&group={group.pk}", {"name": "Reading", "members": [item.pk], "remove_file": "on"})
            group.refresh_from_db()
            self.assertFalse(group.handout)

    def test_individual_editor_only_changes_duration(self):
        course = self.user.subject_set.create(name="Existing course")
        standalone = self.user.libraryitem_set.create(title="Original", subject=course, kind="book")
        for item, url in ((self.first, self.url + f"&edit={self.first.pk}"), (standalone, f"/library/?edit={standalone.pk}")):
            response = self.client.get(url)
            self.assertEqual(list(response.context["edit_form"].fields), ["duration_seconds"])
            response = self.client.post(url, {
                "duration_seconds_hours": 1, "duration_seconds_minutes": 2, "duration_seconds_seconds": 3,
                "note": "Ignored", "title": "Ignored",
            })
            self.assertEqual(response.status_code, 302)
            item.refresh_from_db()
            self.assertEqual(item.duration_seconds, 3723)
            self.assertEqual(item.note, "")
        self.assertEqual(standalone.subject_id, course.pk)
        self.assertEqual(standalone.title, "Original")

    def test_section_rename_keeps_groups_visible(self):
        group = LibraryGroup.objects.create(owner=self.user, package=self.package, section="Trees", name="Basics")
        self.first.group = group
        self.first.save()
        response = self.client.post(self.url + "&edit_item=1", {"name": "Plants", "quantity": 2}, follow=True)
        self.assertContains(response, "Basics")
        group.refresh_from_db()
        self.assertEqual(group.section, "Plants")

    def test_existing_notes_and_file_paths_move_without_loss(self):
        self.first.note = "Old notes"
        self.first.handout = "handouts/existing.pdf"
        self.first.save()
        standalone = self.user.libraryitem_set.create(title="Old single", note="Single notes")
        migration = import_module("planner.migrations.0011_librarygroup_libraryitem_group")
        migration.move_item_notes(apps, SimpleNamespace(connection=connection))
        self.first.refresh_from_db()
        standalone.refresh_from_db()
        self.assertEqual(self.first.group.note, "Old notes")
        self.assertEqual(self.first.group.handout.name, "handouts/existing.pdf")
        self.assertEqual(self.first.group.section, "Trees")
        self.assertEqual(standalone.group.section, "")
        self.assertEqual(standalone.group.note, "Single notes")
        self.assertEqual(self.first.note, "")
        self.assertFalse(self.first.handout)

    def test_video_totals_follow_completion_and_unchecking(self):
        for done, expected in (("1", "00:01:00"), ("0", "00:00:00")):
            response = self.client.post(self.url, {"action": "completion", "item": self.first.pk, "done": done, "playback_speed": "1"}, HTTP_ACCEPT="application/json")
            total = next(row for row in response.json()["video_totals"] if row["name"] == "Trees")
            self.assertEqual(total, {"name": "Trees", "total": "00:03:00", "completed": expected})
            for url in (self.url, "/library/"):
                page = self.client.get(url)
                self.assertContains(page, 'data-video-completed>' + expected)

    def test_dashboard_completion_windows_use_local_dates_and_only_owned_leaves(self):
        midnight = timezone.make_aware(datetime.combine(timezone.localdate(), time.min))
        now = midnight + timedelta(hours=12)
        for days, seconds in ((0, 60), (6, 120), (7, 240), (29, 480), (30, 960)):
            self.user.libraryitem_set.create(done=True, completed_at=midnight - timedelta(days=days), duration_seconds=seconds)
        self.user.libraryitem_set.create(done=True, completed_at=midnight - timedelta(microseconds=1), duration_seconds=30)
        self.user.libraryitem_set.create(done=True, completed_at=None, duration_seconds=5000)
        self.user.libraryitem_set.create(done=False, completed_at=now, duration_seconds=5000)
        self.user.libraryitem_set.create(done=True, completed_at=now + timedelta(days=1), duration_seconds=5000)
        self.user.libraryitem_set.create(done=True, completed_at=now, total=0, duration_seconds=5000)
        User.objects.create_user(username="foreign-progress").libraryitem_set.create(done=True, completed_at=now, duration_seconds=5000)
        with patch("planner.views.timezone.now", return_value=now):
            response = self.client.get("/?day=2000-01-01")
        progress = response.context["library_progress"]
        self.assertEqual(progress["today_seconds"], 60)
        self.assertEqual(progress["week_seconds"], 210)
        self.assertEqual(progress["month_seconds"], 930)
        self.assertContains(response, "Completed today")
        self.assertContains(response, "Last 7 days")
        self.assertContains(response, "Last 30 days")
