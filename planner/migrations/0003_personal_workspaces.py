from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("planner", "0002_curriculum"),
        ("auth", "0012_alter_user_first_name_max_length"),
    ]
    operations = [
        migrations.CreateModel(
            name="StudyProfile",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("purpose", models.CharField(max_length=160)),
                ("goal", models.CharField(max_length=300)),
                ("user", models.OneToOneField(to=settings.AUTH_USER_MODEL, on_delete=django.db.models.deletion.CASCADE)),
            ],
        ),
        migrations.AddField(model_name="subject", name="focus", field=models.CharField(blank=True, max_length=160)),
        migrations.AddField(model_name="subject", name="owner", field=models.ForeignKey(
            to=settings.AUTH_USER_MODEL, null=True, on_delete=django.db.models.deletion.CASCADE)),
        migrations.AddField(model_name="session", name="owner", field=models.ForeignKey(
            to=settings.AUTH_USER_MODEL, null=True, on_delete=django.db.models.deletion.CASCADE)),
        migrations.RemoveField(model_name="subject", name="questions"),
        migrations.RemoveField(model_name="subject", name="weight"),
        migrations.RemoveField(model_name="session", name="active"),
    ]
