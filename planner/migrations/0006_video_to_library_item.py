from django.conf import settings
from django.db import migrations, models


def copy_owners(apps, schema_editor):
    Item = apps.get_model("planner", "LibraryItem")
    Subject = apps.get_model("planner", "Subject")
    owners = Subject.objects.filter(pk=models.OuterRef("subject_id")).values("owner_id")
    Item.objects.update(owner_id=models.Subquery(owners))


class Migration(migrations.Migration):
    dependencies = [("planner", "0005_require_owners")]
    operations = [
        migrations.RenameModel(old_name="Video", new_name="LibraryItem"),
        migrations.AddField(
            model_name="libraryitem", name="owner",
            field=models.ForeignKey(to=settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True),
        ),
        migrations.RunPython(copy_owners, migrations.RunPython.noop),
    ]
