from urllib.parse import urlencode

from django.db import transaction
from django.contrib.auth.models import User
from django.db.models import Count, F, Min, Q, Sum, Value, Window
from django.db.models.functions import Coalesce, NullIf, RowNumber
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import CreateMaterialForm, EditMaterialForm, EditPackageItemForm, ItemForms, LibraryGroupForm, PlaybackSpeedForm
from .models import LibraryGroup, LibraryItem
from .courses import library_course
from .templatetags.planner_locale import duration_clock
from .views import duration, workspace, form_error

def section_items(package):
    return package.items.select_related("subject").annotate(
        section_name=Coalesce(NullIf("section", Value("")), "subject__name", NullIf("title", Value("")), Value(""))
    )


def item_section(item):
    return item.section or (item.subject.name if item.subject_id else item.title)


def package_url(package, section):
    items = section_items(package).filter(section_name=section)
    url = reverse("package", args=[package.pk])
    if not items.exists():
        return url
    return url + "?" + urlencode({"section": section})


def append_items(package, rows):
    items = []
    for row in rows.cleaned_data:
        if not row:
            continue
        name, quantity = row["name"], row["quantity"]
        course = library_course(package.owner, name) if row["add_to_courses"] else None
        for _ in range(quantity):
            items.append(LibraryItem(
                owner_id=package.owner_id, package=package, kind=package.kind,
                position=package.total + len(items) + 1,
                title=name if quantity == 1 else "",
                section=course.name if course else name,
                subject=course,
            ))
    LibraryItem.objects.bulk_create(items, batch_size=500)
    package.total += len(items)
    package.save(update_fields=["total"])
    return items


def update_package_item(package, form):
    name = form.cleaned_data["name"]
    quantity = form.cleaned_data["quantity"]
    package.item_groups.filter(section=form.initial["name"]).update(section=name)
    course = form.course
    if course and course.name != name:
        old_name = course.name
        course.name = name
        course.save(update_fields=["name"])
        # Keep course-labelled sections in other packages in sync as well.
        package.owner.libraryitem_set.filter(subject=course, section=old_name).update(section=name)
        LibraryGroup.objects.filter(owner=package.owner, items__subject=course, section=old_name).update(section=name)
    if form.cleaned_data["add_to_courses"]:
        course = course or library_course(package.owner, name)
    else:
        course = None
    kept = form.items[:quantity]
    package.items.filter(pk__in=[item.pk for item in kept]).update(section=name, subject=course)
    package.items.filter(pk__in=[item.pk for item in kept], title=form.initial["name"]).update(title=name)
    if len(kept) == 1:
        package.items.filter(pk=kept[0].pk).update(title=name)
    if quantity < len(form.items):
        package.items.filter(pk__in=[item.pk for item in form.items[quantity:]]).delete()
        remaining = list(package.items.order_by("position"))
        package.items.update(position=F("position") + package.total)
        for position, item in enumerate(remaining, 1):
            item.position = position
        LibraryItem.objects.bulk_update(remaining, ["position"], batch_size=500)
        package.total = len(remaining)
    else:
        extra = quantity - len(form.items)
        LibraryItem.objects.bulk_create([
            LibraryItem(owner=package.owner, package=package, kind=package.kind,
                        position=package.total + offset + 1, section=name, subject=course)
            for offset in range(extra)
        ], batch_size=500)
        package.total += extra
    package.save(update_fields=["total"])


def video_progress(content):
    totals = content.filter(kind=LibraryItem.Kind.VIDEO, duration_seconds__isnull=False).values(
        item_name=Coalesce(NullIf("section", Value("")), "subject__name", NullIf("title", Value("")), Value(""))
    ).annotate(
        seconds=Sum("duration_seconds"),
        completed_seconds=Sum("duration_seconds", filter=Q(done=True), default=0),
    ).order_by("item_name")
    return [{"name": row["item_name"], "total": duration_clock(row["seconds"]),
             "completed": duration_clock(row["completed_seconds"])} for row in totals]


@workspace
@transaction.atomic
def index(request, pk=None):
    owned = request.user.libraryitem_set
    posting = request.method == "POST"
    targets = owned.select_for_update() if posting else owned.all()
    package = get_object_or_404(targets, pk=pk, total__isnull=False) if pk else None
    editing = request.GET.get("edit", "")
    editing_notes_group = request.GET.get("group", "")
    editing_group = package is not None and request.GET.get("edit_item") == "1"
    selected = request.GET.get("section")
    section_counts = []
    items = owned.filter(package=package).select_related("subject")
    if package:
        items = section_items(package)
        section_counts = list(items.values("section_name").annotate(count=Count("id"), first=Min("position")).order_by("first"))
        if section_counts and selected not in {group["section_name"] for group in section_counts}:
            selected = section_counts[0]["section_name"]
        items = items.filter(section_name=selected).annotate(
            display_number=Window(RowNumber(), order_by=F("position").asc())
        ).order_by("position")
    else:
        selected = None
        items = items.annotate(child_seconds=Sum("items__duration_seconds"), child_pages=Sum("items__pages")).order_by("-id")

    listing_url = request.path + "?" + (urlencode({"section": selected}) if selected is not None else "")
    content = package.items.all() if package else owned.filter(total=None)
    named_groups = request.user.librarygroup_set.filter(package=package, section=selected or "").order_by("id")
    notes_group_form = None
    if editing_notes_group:
        if editing_notes_group == "new" and not package:
            raise Http404
        if editing_notes_group != "new" and not editing_notes_group.isdecimal():
            raise Http404
        notes_group = (LibraryGroup(owner=request.user, package=package, section=selected or "")
                       if editing_notes_group == "new" else get_object_or_404(named_groups, pk=editing_notes_group))
        if posting and request.POST.get("action") == "delete_group" and notes_group.pk:
            notes_group.delete()
            return redirect(listing_url)
        previous_file = notes_group.handout
        notes_group_form = LibraryGroupForm(
            request.POST if posting else None, request.FILES if posting else None,
            instance=notes_group, items=items, auto_id="notes_group_%s",
        )
        if posting and notes_group_form.is_valid():
            saved = notes_group_form.save()
            if previous_file and previous_file.name != saved.handout.name:
                transaction.on_commit(lambda: previous_file.storage.delete(previous_file.name), robust=True)
            return redirect(listing_url)
    group_form = None
    if editing_group:
        if posting:
            User.objects.select_for_update().get(pk=request.user.pk)
        group_items = list(section_items(package).filter(section_name=selected).order_by("position"))
        if not group_items:
            raise Http404
        group_form = EditPackageItemForm(
            request.POST if posting else None, package=package, items=group_items,
            section_names=[group["section_name"] for group in section_counts if group["section_name"] != selected],
            initial={"name": selected, "quantity": len(group_items), "add_to_courses": any(item.subject_id for item in group_items)},
            auto_id="group_%s",
        )
        if posting and group_form.is_valid():
            update_package_item(package, group_form)
            return redirect(package_url(package, group_form.cleaned_data["name"]))
    if posting and request.POST.get("action") == "completion":
        item_id = request.POST.get("item", "")
        if not item_id.isdecimal():
            raise Http404
        item = get_object_or_404(targets, pk=item_id, package=package)
        done = request.POST.get("done") == "1"
        if done != item.done:
            if done and item.total is None and item.kind == LibraryItem.Kind.VIDEO:
                speed_form = PlaybackSpeedForm(request.POST, instance=item)
                if not speed_form.is_valid():
                    if request.headers.get("Accept") == "application/json":
                        return JsonResponse({"errors": speed_form.errors}, status=400)
                    return form_error(request, speed_form, "library")
                item.playback_speed = speed_form.cleaned_data["playback_speed"]
            item.completed_at = timezone.now() if done else None
        item.done = done
        item.save(update_fields=["done", "completed_at", "playback_speed"])
        if request.headers.get("Accept") == "application/json":
            return JsonResponse({"done": item.done, "video_totals": video_progress(content)})
        return redirect(listing_url)
    edit_form = None
    if editing and not editing_group:
        if not editing.isdecimal():
            raise Http404
        item = package if package and editing == str(pk) else get_object_or_404(targets, pk=editing, package=package)
        if item.package_id:
            item.display_number = section_items(package).filter(
                section_name=item_section(item), position__lte=item.position,
            ).count()
        previous_file = item.handout
        edit_form = EditMaterialForm(
            request.POST if posting else None, request.FILES if posting else None,
            user=request.user, instance=item, auto_id="edit_%s",
        )
        if posting and edit_form.is_valid():
            saved = edit_form.save()
            if previous_file and previous_file.name != saved.handout.name:
                transaction.on_commit(lambda: previous_file.storage.delete(previous_file.name), robust=True)
            return redirect(listing_url)

    data = request.POST if posting and not editing and not editing_group and not editing_notes_group else None
    form = None if package else CreateMaterialForm(data)
    adding = data is not None
    needs_rows = package is not None or (adding and data.get("format") == "package")
    rows = ItemForms(data if adding and needs_rows else None, prefix="items", existing=package.total if package else 0)
    if adding and (not form or form.is_valid()) and (not needs_rows or rows.is_valid()):
        if not package:
            package = form.save(commit=False)
            package.owner = request.user
            package.total = 0 if needs_rows else None
            package.save()
            if not needs_rows:
                return redirect("library")
        first_new = append_items(package, rows)[0]
        return redirect(package_url(package, item_section(first_new)))

    total_seconds = content.aggregate(seconds=Sum("duration_seconds"))["seconds"] or 0
    listing = list(items)
    groups = list(named_groups)
    groups_by_id = {group.pk: group for group in groups}
    for group in groups:
        group.listing = []
    listing_blocks = []
    seen_groups = set()
    for item in listing:
        group = groups_by_id.get(item.group_id)
        # Wrap adjacent members only: grouping must never reorder the items.
        if not listing_blocks or listing_blocks[-1]["group"] != group:
            listing_blocks.append({"group": group, "listing": [],
                                   "continued": bool(group and group.pk in seen_groups)})
        listing_blocks[-1]["listing"].append(item)
        if group:
            group.listing.append(item)
            seen_groups.add(group.pk)
    for group in groups:
        if not group.listing:
            listing_blocks.append({"group": group, "listing": [], "continued": False})
    return render(request, "library.html", {
        "page": "library", "package": package, "listing": listing, "form": form,
        "listing_blocks": listing_blocks,
        "named_groups": groups, "notes_group_form": notes_group_form,
        "edit_form": edit_form, "group_form": group_form, "rows": rows, "sections": section_counts,
        "selected": selected, "listing_url": listing_url,
        "total_time": duration(total_seconds),
        "video_totals": video_progress(content),
    })


@workspace
@require_POST
@transaction.atomic
def delete(request, pk):
    owned = request.user.libraryitem_set
    item = get_object_or_404(owned, pk=pk)
    if not item.package_id:
        item.delete()
        return redirect("library")
    package = get_object_or_404(owned.select_for_update(), pk=item.package_id)
    if package.total == 1:
        return redirect("package", pk=package.pk)
    item.refresh_from_db()
    position = item.position
    section = item_section(item)
    item.delete()
    # Shift temporarily outside the numbered range to avoid unique position conflicts.
    package.items.filter(position__gt=position).update(position=F("position") + package.total)
    package.items.filter(position__gt=package.total).update(position=F("position") - package.total - 1)
    package.total -= 1
    package.save(update_fields=["total"])
    return redirect(package_url(package, section))


@workspace
def download(request, pk, group=False):
    item = get_object_or_404(request.user.librarygroup_set if group else request.user.libraryitem_set, pk=pk)
    if not item.handout:
        raise Http404
    try:
        file = item.handout.open("rb")
    except FileNotFoundError:
        raise Http404
    return FileResponse(file, as_attachment=True, filename=item.filename, content_type="application/octet-stream")
