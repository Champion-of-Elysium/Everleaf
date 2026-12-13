from django.db import migrations


def retire_shared_workspace(apps, schema_editor):
    Subject = apps.get_model("planner", "Subject")
    Task = apps.get_model("planner", "Task")
    Session = apps.get_model("planner", "Session")
    # Only discard untouched examples from the former shared workspace.
    for pk, title, minutes in [
        (1, "Review trees and graphs", 45),
        (2, "Practice sorting algorithms", 30),
        (3, "Build academic vocabulary", 25),
    ]:
        Task.objects.filter(pk=pk, title=title, minutes=minutes, done=False).delete()
    Subject.objects.filter(task__isnull=True, session__isnull=True, video__isnull=True).delete()
    if Subject.objects.exists():
        # Shared records have no verified owner. Keep them inaccessible to new users.
        User = apps.get_model("auth", "User")
        archive = User.objects.create(username="legacy-workspace", password="!", is_active=False)
        Subject.objects.update(owner=archive)
        Session.objects.update(owner=archive)


class Migration(migrations.Migration):
    dependencies = [("planner", "0003_personal_workspaces")]
    operations = [migrations.RunPython(retire_shared_workspace)]
