from datetime import date, datetime, time
from functools import wraps
from urllib.parse import urlencode

from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User
from django.views.decorators.cache import never_cache
from django.db import IntegrityError, transaction
from django.db.models import Count, Sum, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from .forms import CourseForms, ProfileForm, ShamsiDayForm, TaskForm, VideoForm
from .models import Session, StudyProfile, Task, Video


def register(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    form = UserCreationForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                user = form.save()
        except IntegrityError:
            form.add_error("username", _("This username is already taken."))
        else:
            login(request, user)
            return redirect("setup")
    return render(request, "account.html", {"form": form, "registering": True})


@login_required
@transaction.atomic
def setup(request):
    user = request.user
    data = None
    if request.method == "POST":
        user = User.objects.select_for_update().get(pk=user.pk)
        data = request.POST
    profile = StudyProfile.objects.filter(user=user).first()
    form = ProfileForm(data, instance=profile)
    courses = CourseForms(data, instance=user, prefix="courses")
    if data is not None and form.is_valid() and courses.is_valid():
        if courses.initial_form_count() != user.subject_set.count():
            return redirect("setup")
        form.instance.user = user
        form.save()
        courses.save()
        return redirect("dashboard")
    return render(request, "setup.html", {"form": form, "courses": courses, "editing": bool(profile)})


def workspace(view):
    @never_cache
    @login_required
    @wraps(view)
    def checked(request, *args, **kwargs):
        if not hasattr(request.user, "studyprofile"):
            return redirect("setup")
        return view(request, *args, **kwargs)
    return checked


def duration(seconds):
    hours, remainder = divmod(int(seconds), 3600)
    minutes = remainder // 60
    if hours:
        return _("%(hours)dh %(minutes)02dm") % {"hours": hours, "minutes": minutes}
    if minutes or not seconds:
        return _("%(minutes)dm") % {"minutes": minutes}
    return _("%(seconds)ds") % {"seconds": int(seconds)}


@workspace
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
    user_tasks = Task.objects.filter(subject__owner=request.user)
    sessions = request.user.session_set
    tasks = user_tasks.filter(day=day).select_related("subject").order_by("id")
    planned = user_tasks.filter(day=today).aggregate(n=Count("id"), done=Count("id", filter=Q(done=True)))
    midnight = timezone.make_aware(datetime.combine(today, time.min))
    now = timezone.now()
    studied = sum(((s.end or now) - max(s.start, midnight)).total_seconds()
                  for s in sessions.filter(Q(end__gt=midnight) | Q(end=None), start__lte=now))
    video = Video.objects.filter(subject__owner=request.user).aggregate(minutes=Sum("minutes"), count=Count("id"))
    return render(request, "dashboard.html", {
        "page": "dashboard", "today": today, "day": day, "tasks": tasks,
        "planned": planned, "study_time": duration(studied), "video": video,
        "video_time": duration((video["minutes"] or 0) * 60),
        "subjects": request.user.subject_set.order_by("id"), "active": sessions.filter(end=None).select_related("subject").first(),
        "recent": [(s, duration(s.seconds)) for s in sessions.exclude(end=None).select_related("subject").order_by("-end")[:5]],
    })


@workspace
def subjects(request):
    totals = {}
    now = timezone.now()
    for s in request.user.session_set.all():
        totals[s.subject_id] = totals.get(s.subject_id, 0) + ((s.end or now) - s.start).total_seconds()
    rows = [(s, duration(totals.get(s.pk, 0))) for s in request.user.subject_set.order_by("id")]
    return render(request, "subjects.html", {"page": "subjects", "rows": rows})


@workspace
def library(request):
    entries = list(request.user.subject_set.order_by("id").prefetch_related("video_set"))
    rows = [(s, duration(sum(v.minutes for v in s.video_set.all()) * 60)) for s in entries]
    return render(request, "library.html", {"page": "library", "subjects": entries, "rows": rows})


def form_error(request, form, back):
    return render(request, "error.html", {"form": form, "back": back}, status=400)


def day_redirect(day):
    return redirect(reverse("dashboard") + "?" + urlencode({"day": day}))


@workspace
@require_POST
def save_task(request):
    obj = get_object_or_404(Task, subject__owner=request.user, pk=request.POST["id"]) if request.POST.get("id") else None
    data = request.POST.copy()
    if "shamsi_day" in data:
        selection = ShamsiDayForm(data)
        if not selection.is_valid():
            return form_error(request, selection, "dashboard")
        data["day"] = selection.cleaned_data["shamsi_day"].isoformat()
    form = TaskForm(data, instance=obj, user=request.user)
    if not form.is_valid():
        return form_error(request, form, "dashboard")
    return day_redirect(form.save().day)


@workspace
@require_POST
def task_action(request, pk, action):
    task = get_object_or_404(Task, subject__owner=request.user, pk=pk)
    if action == "delete":
        task.delete()
    elif action == "status":
        Task.objects.filter(pk=pk).update(done=request.POST.get("done") == "1")
    else:
        raise Http404
    return day_redirect(task.day)


@workspace
@require_POST
def start_timer(request):
    subject = get_object_or_404(request.user.subject_set, pk=request.POST.get("subject"))
    try:
        with transaction.atomic():
            request.user.session_set.create(subject=subject, start=timezone.now())
    except IntegrityError:
        if not request.user.session_set.filter(end=None).exists():
            raise
    return redirect("dashboard")


@workspace
@require_POST
def stop_timer(request, pk):
    request.user.session_set.filter(pk=pk, end=None).update(end=timezone.now())
    return redirect("dashboard")


@workspace
@require_POST
def add_videos(request):
    form = VideoForm(request.POST, user=request.user)
    if not form.is_valid():
        return form_error(request, form, "library")
    data = form.cleaned_data
    Video.objects.bulk_create([
        Video(subject=data["subject"], title=f"{data['title']} {i}" if data["count"] > 1 else data["title"], minutes=m)
        for i, m in enumerate(data["minutes"], 1)
    ])
    return redirect("library")


@workspace
@require_POST
def delete_video(request, pk):
    get_object_or_404(Video, subject__owner=request.user, pk=pk).delete()
    return redirect("library")

