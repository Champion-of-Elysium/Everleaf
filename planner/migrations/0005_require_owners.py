from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("planner", "0004_retire_shared_workspace")]
    operations = [
        migrations.AlterField(model_name="subject", name="owner", field=models.ForeignKey(
            to=settings.AUTH_USER_MODEL, on_delete=models.CASCADE)),
        migrations.AlterField(model_name="session", name="owner", field=models.ForeignKey(
            to=settings.AUTH_USER_MODEL, on_delete=models.CASCADE)),
        migrations.AddConstraint(model_name="session", constraint=models.UniqueConstraint(
            fields=["owner"], condition=models.Q(end__isnull=True), name="one_running_timer_per_user")),
    ]
