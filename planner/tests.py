from datetime import date, datetime, timedelta, timezone as dt_timezone
from unittest.mock import patch
from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from .models import Session, StudyProfile, Subject, Task, Video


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

    def test_video_count_and_totals(self):
        data = {"subject": self.subject.pk, "title": "Trees", "count": 2, "durations": "25"}
        self.assertEqual(self.client.post("/videos/add/", data).status_code, 400)
        self.assertFalse(Video.objects.exists())
        response = self.client.post("/videos/add/", {**data, "durations": "25, 45"}, follow=True)
        self.assertContains(response, "1h 10m")
        self.assertContains(self.client.get("/"), "1h 10m")
        self.client.post(f"/videos/{Video.objects.first().pk}/delete/")
        self.assertContains(self.client.get("/library/"), "45m")


    @patch("planner.translation.translate_phrase")
    def test_saved_text_follows_language_without_replacing_originals(self, translate):
        translate.side_effect = lambda text, pair: f"{pair}({text})"
        self.subject.focus = "Plant biology"
        self.subject.save()
        Task.objects.create(subject=self.subject, title="Read chapter", minutes=10, day=timezone.localdate())
        Video.objects.create(subject=self.subject, title="Training 2", minutes=15)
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
        self.assertContains(self.client.get("/library/"), "کتابخانهٔ ویدیو")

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
        video = Video.objects.create(subject=course, title="Private video", minutes=50)
        running = other.session_set.create(subject=course, start=timezone.now())
        for path in ["/", "/subjects/", "/library/", "/setup/"]:
            page = self.client.get(path)
            self.assertNotContains(page, "Private course")
            self.assertNotContains(page, "Private task")
            self.assertNotContains(page, "Private video")
        self.assertEqual(self.client.post(f"/tasks/{task.pk}/delete/").status_code, 404)
        self.assertEqual(self.client.post(f"/videos/{video.pk}/delete/").status_code, 404)
        self.assertEqual(self.client.post("/timer/start/", {"subject": course.pk}).status_code, 404)
        self.client.post(f"/timer/{running.pk}/stop/")
        self.client.post("/timer/start/", {"subject": self.subject.pk})
        self.assertEqual(Session.objects.filter(end=None).count(), 2)
        data = {"subject": course.pk, "title": "Test", "minutes": 10, "day": timezone.localdate()}
        self.assertEqual(self.client.post("/tasks/save/", data).status_code, 400)
        self.assertEqual(self.client.post("/videos/add/", {**data, "count": 1, "durations": "5"}).status_code, 400)
        self.assertEqual(Task.objects.count(), 1)
        self.assertEqual(Video.objects.count(), 1)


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

