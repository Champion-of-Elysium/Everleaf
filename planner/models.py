from django.conf import settings
from django.db import models


class StudyProfile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    purpose = models.CharField(max_length=160)
    goal = models.CharField(max_length=300)


class Subject(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    name = models.CharField(max_length=90)
    focus = models.CharField(max_length=160, blank=True)

    def __str__(self):
        return self.name


class Task(models.Model):
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE)
    title = models.CharField(max_length=120)
    day = models.DateField(db_index=True)
    minutes = models.PositiveIntegerField()
    done = models.BooleanField(default=False)


class Session(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    subject = models.ForeignKey(Subject, on_delete=models.PROTECT)
    start = models.DateTimeField()
    end = models.DateTimeField(null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["owner"], condition=models.Q(end__isnull=True), name="one_running_timer_per_user"),
        ]

    @property
    def seconds(self):
        return int((self.end - self.start).total_seconds()) if self.end else 0


class Video(models.Model):
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE)
    minutes = models.PositiveIntegerField()
    title = models.CharField(max_length=100)

