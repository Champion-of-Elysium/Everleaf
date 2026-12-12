from django.db import migrations
from django.utils import timezone

SUBJECTS = [
    ("English Language", 1, 25), ("Statistics and Probability", 2, 6),
    ("Discrete Mathematics", 2, 7), ("Linear Algebra", 2, 7),
    ("Logic Circuits", 4, 5), ("Computer Architecture", 4, 5),
    ("Theory of Languages and Machines", 4, 5), ("Fundamentals of Computing and Programming", 4, 5),
    ("Data Structures", 4, 4), ("Algorithm Design", 4, 4),
    ("Artificial Intelligence", 4, 5), ("Operating Systems", 4, 5),
]


def seed(apps, schema_editor):
    Subject = apps.get_model("planner", "Subject")
    Task = apps.get_model("planner", "Task")
    subjects = [Subject.objects.create(name=n, weight=w, questions=q) for n, w, q in SUBJECTS]
    for index, title, minutes in [(8, "Review trees and graphs", 45), (9, "Practice sorting algorithms", 30), (0, "Build academic vocabulary", 25)]:
        Task.objects.create(subject=subjects[index], title=title, minutes=minutes, day=timezone.localdate())


class Migration(migrations.Migration):
    dependencies = [("planner", "0001_initial")]
    operations = [migrations.RunPython(seed)]

