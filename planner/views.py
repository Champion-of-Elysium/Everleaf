from datetime import date, datetime, time, timedelta
from collections import defaultdict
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

from .forms import CompletionDateForm, CourseForms, ProfileForm, ShamsiDayForm, TaskForm
from .models import LibraryItem, Session, StudyProfile, Task
from .progress import duration_totals, package_overview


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
    minutes, remaining_seconds = divmod(remainder, 60)
    if remaining_seconds and (hours or minutes):
        base = duration(int(seconds) - remaining_seconds)
        return base + " " + _("%(seconds)ds") % {"seconds": remaining_seconds}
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
    studied += sum(item.study_seconds for item in request.user.libraryitem_set.filter(
        total=None, done=True, completed_at__gte=midnight, completed_at__lte=now,
    ).only("done", "total", "completed_at", "duration_seconds", "kind", "playback_speed").iterator())
    video = request.user.libraryitem_set.filter(kind=LibraryItem.Kind.VIDEO, total=None).aggregate(seconds=Sum("duration_seconds"), count=Count("id"))
    library_progress = request.user.libraryitem_set.filter(total=None).aggregate(
        **duration_totals(),
        **{name: Sum("duration_seconds", default=0, filter=Q(
            done=True, completed_at__gte=midnight - timedelta(days=days - 1), completed_at__lte=now,
        )) for name, days in (("today_seconds", 1), ("week_seconds", 7), ("month_seconds", 30))},
    )
    overdue = user_tasks.filter(day__lt=today, done=False)
    return render(request, "dashboard.html", {
        "page": "dashboard", "today": today, "day": day, "tasks": tasks,
        "planned": planned, "study_time": duration(studied), "video": video,
        "video_time": duration(video["seconds"] or 0),
        "library_progress": library_progress,
        "remaining_time": duration(library_progress["overall_seconds"] - library_progress["progressed_seconds"]),
        "overdue_count": overdue.count(), "overdue_day": overdue.order_by("day").values_list("day", flat=True).first(),
        "packages": package_overview(request.user),
        "subjects": request.user.subject_set.order_by("id"), "active": sessions.filter(end=None).select_related("subject").first(),
        "recent": [(s, duration(s.seconds)) for s in sessions.exclude(end=None).select_related("subject").order_by("-end")[:5]],
    })


@workspace
def subjects(request):
    date_item = None
    date_form = CompletionDateForm(request.POST if request.method == "POST" else None)
    if request.method == "POST":
        item_id = request.POST.get("item", "")
        if not item_id.isdecimal():
            raise Http404
        date_item = get_object_or_404(
            request.user.libraryitem_set, pk=item_id, total=None, done=True,
            subject__owner=request.user,
        )
        if date_form.is_valid():
            completed_at = timezone.make_aware(datetime.combine(date_form.cleaned_data["completion_date"], time.min))
            request.user.libraryitem_set.filter(pk=date_item.pk, done=True, completed_at=None).update(completed_at=completed_at)
            return redirect(reverse("subjects") + f"?course={date_item.subject_id}#course-details-{date_item.subject_id}")
    expanded_course = str(date_item.subject_id) if date_item else request.GET.get("course", "")
    totals = {}
    focus_sessions = defaultdict(list)
    completed_items = defaultdict(list)
    course_tasks = defaultdict(list)
    now = timezone.now()
    for session in request.user.session_set.order_by("-start"):
        seconds = int(((session.end or now) - session.start).total_seconds())
        totals[session.subject_id] = totals.get(session.subject_id, 0) + seconds
        focus_sessions[session.subject_id].append((session, duration(seconds)))
    for item in request.user.libraryitem_set.filter(total=None, done=True, subject__isnull=False).select_related("package").order_by("-completed_at", "-id"):
        item.completion_day = timezone.localdate(item.completed_at) if item.completed_at else None
        if item.completed_at and item.completed_at <= now:
            totals[item.subject_id] = totals.get(item.subject_id, 0) + item.study_seconds
        completed_items[item.subject_id].append(item)
    for task in Task.objects.filter(subject__owner=request.user).order_by("-day", "-id"):
        course_tasks[task.subject_id].append(task)
    progress = {
        row["subject_id"]: row
        for row in request.user.libraryitem_set.filter(total=None, subject__isnull=False)
        .values("subject_id").annotate(**duration_totals())
    }
    rows = []
    for course in request.user.subject_set.order_by("id"):
        content = progress.get(course.pk, {})
        course.overall_seconds = content.get("overall_seconds", 0)
        course.progressed_seconds = content.get("progressed_seconds", 0)
        course.focus_sessions = focus_sessions[course.pk]
        course.completed_items = completed_items[course.pk]
        course.tasks = course_tasks[course.pk]
        course.expanded = str(course.pk) == expanded_course
        rows.append((course, duration(totals.get(course.pk, 0))))
    return render(request, "subjects.html", {
        "page": "subjects", "rows": rows, "date_form": date_form, "date_item": date_item,
    })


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

