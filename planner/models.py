from django.db import models


class Subject(models.Model):
    name = models.CharField(max_length=90)
    weight = models.PositiveSmallIntegerField()
    questions = models.PositiveSmallIntegerField()

    def __str__(self):
        return self.name


class Task(models.Model):
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE)
    title = models.CharField(max_length=120)
    day = models.DateField(db_index=True)
    minutes = models.PositiveIntegerField()
    done = models.BooleanField(default=False)


class Session(models.Model):
    subject = models.ForeignKey(Subject, on_delete=models.PROTECT)
    start = models.DateTimeField()
    end = models.DateTimeField(null=True)
    active = models.BooleanField(null=True, unique=True, default=True)

    @property
    def seconds(self):
        return int((self.end - self.start).total_seconds()) if self.end else 0


class Video(models.Model):
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE)
    minutes = models.PositiveIntegerField()
    title = models.CharField(max_length=100)

