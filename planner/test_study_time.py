from datetime import datetime, time, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone

from .models import LibraryItem, StudyProfile


class CompletedStudyTimeTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="study-time")
        StudyProfile.objects.create(user=self.user, purpose="Learn", goal="Finish")
        self.course = self.user.subject_set.create(name="Botany")
        self.client.force_login(self.user)
        self.item = self.user.libraryitem_set.create(subject=self.course, duration_seconds=3600)
        self.midnight = timezone.make_aware(datetime.combine(timezone.localdate(), time.min))
        self.now = self.midnight + timedelta(hours=12)

    def complete(self, item=None, **data):
        item = item or self.item
        url = f"/library/package/{item.package_id}/" if item.package_id else "/library/"
        return self.client.post(url, {"action": "completion", "item": item.pk, "done": "1", **data}, HTTP_ACCEPT="application/json")

    def test_video_speed_adds_to_timer_and_course_time_without_changing_content_progress(self):
        self.user.session_set.create(subject=self.course, start=self.now - timedelta(minutes=10), end=self.now)
        with patch("django.utils.timezone.now", return_value=self.now):
            self.assertEqual(self.complete(playback_speed="2").status_code, 200)
            page = self.client.get("/")
            self.assertEqual(page.context["study_time"], "40m")
            self.assertEqual(page.context["library_progress"]["progressed_seconds"], 3600)
            self.assertEqual(self.client.get("/subjects/").context["rows"][0][1], "40m")
        self.item.refresh_from_db()
        self.assertEqual(self.item.playback_speed, Decimal("2"))
        self.assertEqual(self.item.study_seconds, 1800)
        self.assertEqual(self.item.duration_seconds, 3600)

    def test_repeat_completion_is_idempotent_and_unchecking_removes_time(self):
        with patch("django.utils.timezone.now", return_value=self.now):
            self.complete(playback_speed="2")
        with patch("django.utils.timezone.now", return_value=self.now + timedelta(days=1)):
            self.complete(playback_speed="1")
        self.item.refresh_from_db()
        self.assertEqual(self.item.completed_at, self.now)
        self.assertEqual(self.item.playback_speed, Decimal("2"))
        with patch("django.utils.timezone.now", return_value=self.now):
            self.assertEqual(self.client.get("/").context["study_time"], "30m")
            self.complete(done="0")
            self.assertEqual(self.client.get("/").context["study_time"], "0m")
            self.assertEqual(self.client.get("/subjects/").context["rows"][0][1], "0m")
            self.complete(playback_speed="1.5")
            self.assertEqual(self.client.get("/").context["study_time"], "40m")

    def test_invalid_or_missing_speed_never_marks_video_complete(self):
        for value in (None, "", "0", "-1", "0.24", "4.01", "NaN", "Infinity", "text", "1.234"):
            with self.subTest(speed=value):
                response = self.complete(**({} if value is None else {"playback_speed": value}))
                self.assertEqual(response.status_code, 400)
                self.assertIn("playback_speed", response.json()["errors"])
                self.item.refresh_from_db()
                self.assertFalse(self.item.done)
                self.assertIsNone(self.item.completed_at)

    def test_daily_time_uses_local_completion_day_and_owned_leaves_only(self):
        for completed_at in (self.midnight, self.midnight - timedelta(microseconds=1), self.now + timedelta(days=1), None):
            self.user.libraryitem_set.create(done=True, duration_seconds=120, playback_speed="2", completed_at=completed_at)
        self.user.libraryitem_set.create(done=False, duration_seconds=500, completed_at=self.now)
        self.user.libraryitem_set.create(done=True, total=0, duration_seconds=500, completed_at=self.now)
        User.objects.create_user(username="other-study").libraryitem_set.create(done=True, duration_seconds=500, completed_at=self.now)
        with patch("django.utils.timezone.now", return_value=self.now):
            self.assertEqual(self.client.get("/").context["study_time"], "1m")

    def test_package_child_nonvideo_and_missing_duration(self):
        package = self.user.libraryitem_set.create(total=1, duration_seconds=9000)
        child = package.items.create(owner=self.user, position=1, duration_seconds=90)
        audio = self.user.libraryitem_set.create(kind=LibraryItem.Kind.AUDIO, duration_seconds=60)
        missing = self.user.libraryitem_set.create()
        with patch("django.utils.timezone.now", return_value=self.now):
            self.assertEqual(self.complete(package).status_code, 200)
            self.assertEqual(self.complete(child, playback_speed="1.5").status_code, 200)
            self.assertEqual(self.complete(audio).status_code, 200)
            self.assertEqual(self.complete(missing, playback_speed="2").status_code, 200)
            self.assertEqual(self.client.get("/").context["study_time"], "2m")

    def test_speed_correction_and_duration_edit_update_original_day(self):
        with patch("django.utils.timezone.now", return_value=self.now):
            self.complete(playback_speed="1")
            response = self.client.post(f"/library/?edit={self.item.pk}", {
                "duration_seconds_minutes": 30, "playback_speed": "2",
            })
            self.assertEqual(response.status_code, 302)
            self.assertEqual(self.client.get("/").context["study_time"], "15m")
        self.item.refresh_from_db()
        self.assertEqual(self.item.completed_at, self.now)

    def test_rounding_and_legacy_completions_default_to_normal_speed(self):
        self.item.done = True
        self.item.completed_at = self.now
        self.assertEqual(self.item.study_seconds, 3600)
        self.item.duration_seconds = 5
        self.item.playback_speed = Decimal("2")
        self.assertEqual(self.item.study_seconds, 3)
        self.item.playback_speed = Decimal("0.25")
        self.assertEqual(self.item.study_seconds, 20)

    def test_foreign_completion_cannot_add_study_time(self):
        foreign = User.objects.create_user(username="foreign-study").libraryitem_set.create(duration_seconds=60)
        self.assertEqual(self.complete(foreign, playback_speed="2").status_code, 404)
