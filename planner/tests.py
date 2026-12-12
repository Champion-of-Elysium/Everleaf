from datetime import timedelta
from django.test import TestCase
from django.utils import timezone
from .models import Session, Subject, Task, Video


class WorkspaceTests(TestCase):
    def setUp(self):
        self.subject = Subject.objects.get(name="Data Structures")

    def test_curriculum_and_daily_plan(self):
        response = self.client.get("/subjects/")
        self.assertContains(response, "Data Structures")
        self.assertEqual(sum(s.questions for s in Subject.objects.all()), 83)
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

