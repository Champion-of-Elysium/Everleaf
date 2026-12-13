from django.db import migrations


class Migration(migrations.Migration):
    # Keep the migration name for existing databases. New installs start empty.
    dependencies = [("planner", "0001_initial")]
    operations = []

