from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("planner", "0009_library_duration_seconds")]

    operations = [
        migrations.AddField(
            model_name="libraryitem",
            name="completed_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
