from pathlib import Path
from decimal import Decimal, ROUND_HALF_UP
from uuid import uuid4

from django.conf import settings
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models, transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.utils.translation import gettext_lazy as _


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


def handout_path(instance, filename):
    return f"handouts/{instance.owner_id}/{uuid4().hex}/{Path(filename).name}"


class LibraryGroup(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    package = models.ForeignKey("LibraryItem", on_delete=models.CASCADE, null=True, blank=True, related_name="item_groups")
    section = models.CharField(max_length=100, blank=True)
    name = models.CharField(max_length=160)
    note = models.TextField(max_length=2000, blank=True)
    handout = models.FileField(upload_to=handout_path, max_length=300, blank=True)

    @property
    def filename(self):
        return Path(self.handout.name).name if self.handout else ""


class LibraryItem(models.Model):
    class Kind(models.TextChoices):
        VIDEO = "video", _("Video")
        BOOK = "book", _("Book")
        AUDIO = "audio", _("Audio")
        DOCUMENT = "document", _("Document")
        OTHER = "other", _("Other")

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    subject = models.ForeignKey(Subject, on_delete=models.SET_NULL, null=True, blank=True)
    kind = models.CharField(max_length=12, choices=Kind.choices, default=Kind.VIDEO)
    title = models.CharField(max_length=160, blank=True)
    # A package has a total. Its numbered items point back to it.
    total = models.PositiveIntegerField(null=True, blank=True)
    package = models.ForeignKey("self", on_delete=models.CASCADE, null=True, related_name="items")
    position = models.PositiveIntegerField(null=True)
    section = models.CharField(max_length=100, blank=True)
    group = models.ForeignKey(LibraryGroup, on_delete=models.SET_NULL, null=True, blank=True, related_name="items")
    done = models.BooleanField(default=False)
    completed_at = models.DateTimeField(null=True, blank=True)
    duration_seconds = models.PositiveBigIntegerField(null=True, blank=True)
    playback_speed = models.DecimalField(
        max_digits=3, decimal_places=2, default=Decimal("1.00"),
        validators=[MinValueValidator(Decimal("0.25")), MaxValueValidator(Decimal("4.00"))],
    )
    pages = models.PositiveIntegerField(null=True, blank=True)
    note = models.TextField(max_length=2000, blank=True)
    handout = models.FileField(upload_to=handout_path, max_length=300, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["package", "position"], name="unique_package_position"),
            models.CheckConstraint(condition=models.Q(playback_speed__gte=Decimal("0.25"), playback_speed__lte=Decimal("4.00")), name="valid_playback_speed"),
        ]

    @property
    def study_seconds(self):
        if not self.done or self.total is not None or not self.completed_at or not self.duration_seconds:
            return 0
        speed = Decimal(self.playback_speed) if self.kind == self.Kind.VIDEO else Decimal(1)
        return int((Decimal(self.duration_seconds) / speed).quantize(Decimal(1), rounding=ROUND_HALF_UP))

    @property
    def filename(self):
        return Path(self.handout.name).name if self.handout else ""


@receiver(post_delete, sender=LibraryItem)
@receiver(post_delete, sender=LibraryGroup)
def delete_handout(sender, instance, **kwargs):
    if instance.handout:
        transaction.on_commit(lambda: instance.handout.delete(save=False), robust=True)

