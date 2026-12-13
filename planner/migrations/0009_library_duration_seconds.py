from django.db import migrations, models
from django.db.models import F


def to_seconds(apps, schema_editor):
    items = apps.get_model("planner", "LibraryItem").objects.using(schema_editor.connection.alias)
    items.update(duration_seconds=F("duration_seconds") * 60)


def to_minutes(apps, schema_editor):
    items = apps.get_model("planner", "LibraryItem").objects.using(schema_editor.connection.alias)
    items.update(duration_seconds=F("duration_seconds") / 60)


class Migration(migrations.Migration):
    dependencies = [("planner", "0008_libraryitem_done")]
    operations = [
        migrations.RenameField("libraryitem", "minutes", "duration_seconds"),
        migrations.AlterField("libraryitem", "duration_seconds", models.PositiveBigIntegerField(null=True, blank=True)),
        migrations.RunPython(to_seconds, to_minutes),
    ]
