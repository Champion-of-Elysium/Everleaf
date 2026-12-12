from datetime import date, datetime, time, timedelta
from urllib.parse import urlencode

from django.db import IntegrityError, transaction
from django.db.models import Count, Sum, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from .forms import ShamsiDayForm, TaskForm, VideoForm
from .models import Session, Subject, Task, Video


def duration(seconds):
    hours, remainder = divmod(int(seconds), 3600)
    minutes = remainder // 60
    if hours:
        return _("%(hours)dh %(minutes)02dm") % {"hours": hours, "minutes": minutes}
    if minutes or not seconds:
        return _("%(minutes)dm") % {"minutes": minutes}
    return _("%(seconds)ds") % {"seconds": int(seconds)}


def dashboard(request):
    if "shamsi_day" in request.GET:
        selection = ShamsiDayForm(request.GET)
        if not selection.is_valid():
            return form_error(request, selection, "dashboard")
        return day_redirect(selection.cleaned_data["shamsi_day"])
    today = timezone.localdate()
    try:
        day = date.fromisoformat(request.GET.get("day", today.isoformat()))
    except ValueError:
        day = today
    tasks = Task.objects.filter(day=day).select_related("subject").order_by("id")
    planned = Task.objects.filter(day=today).aggregate(n=Count("id"), done=Count("id", filter=Q(done=True)))
    midnight = timezone.make_aware(datetime.combine(today, time.min))
    now = timezone.now()
    studied = sum(((s.end or now) - max(s.start, midnight)).total_seconds()
                  for s in Session.objects.filter(Q(end__gt=midnight) | Q(end=None), start__lte=now))
    video = Video.objects.aggregate(minutes=Sum("minutes"), count=Count("id"))
    return render(request, "dashboard.html", {
        "page": "dashboard", "today": today, "day": day, "tasks": tasks,
        "planned": planned, "study_time": duration(studied), "video": video,
        "video_time": duration((video["minutes"] or 0) * 60),
        "subjects": Subject.objects.order_by("id"), "active": Session.objects.filter(active=True).select_related("subject").first(),
        "recent": [(s, duration(s.seconds)) for s in Session.objects.exclude(end=None).select_related("subject").order_by("-end")[:5]],
    })


def subjects(request):
    totals = {}
    now = timezone.now()
    for s in Session.objects.all():
        totals[s.subject_id] = totals.get(s.subject_id, 0) + ((s.end or now) - s.start).total_seconds()
    rows = [(s, duration(totals.get(s.pk, 0))) for s in Subject.objects.order_by("id")]
    return render(request, "subjects.html", {"page": "subjects", "rows": rows})


def library(request):
    entries = list(Subject.objects.order_by("id").prefetch_related("video_set"))
    rows = [(s, duration(sum(v.minutes for v in s.video_set.all()) * 60)) for s in entries]
    return render(request, "library.html", {"page": "library", "subjects": entries, "rows": rows})


def form_error(request, form, back):
    return render(request, "error.html", {"form": form, "back": back}, status=400)


def day_redirect(day):
    return redirect(reverse("dashboard") + "?" + urlencode({"day": day}))


@require_POST
def save_task(request):
    obj = get_object_or_404(Task, pk=request.POST["id"]) if request.POST.get("id") else None
    data = request.POST.copy()
    if "shamsi_day" in data:
        selection = ShamsiDayForm(data)
        if not selection.is_valid():
            return form_error(request, selection, "dashboard")
        data["day"] = selection.cleaned_data["shamsi_day"].isoformat()
    form = TaskForm(data, instance=obj)
    if not form.is_valid():
        return form_error(request, form, "dashboard")
    return day_redirect(form.save().day)


@require_POST
def task_action(request, pk, action):
    task = get_object_or_404(Task, pk=pk)
    if action == "delete":
        task.delete()
    elif action == "status":
        Task.objects.filter(pk=pk).update(done=request.POST.get("done") == "1")
    else:
        raise Http404
    return day_redirect(task.day)


@require_POST
def start_timer(request):
    subject = get_object_or_404(Subject, pk=request.POST.get("subject"))
    try:
        with transaction.atomic():
            Session.objects.create(subject=subject, start=timezone.now())
    except IntegrityError:
        if not Session.objects.filter(active=True).exists():
            raise
    return redirect("dashboard")


@require_POST
def stop_timer(request, pk):
    Session.objects.filter(pk=pk, active=True).update(end=timezone.now(), active=None)
    return redirect("dashboard")


@require_POST
def add_videos(request):
    form = VideoForm(request.POST)
    if not form.is_valid():
        return form_error(request, form, "library")
    data = form.cleaned_data
    Video.objects.bulk_create([
        Video(subject=data["subject"], title=f"{data['title']} {i}" if data["count"] > 1 else data["title"], minutes=m)
        for i, m in enumerate(data["minutes"], 1)
    ])
    return redirect("library")


@require_POST
def delete_video(request, pk):
    get_object_or_404(Video, pk=pk).delete()
    return redirect("library")

