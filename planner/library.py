from urllib.parse import urlencode

from django.db import transaction
from django.db.models import Count, F, Min, Sum, Value, Window
from django.db.models.functions import Coalesce, NullIf, RowNumber
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from .forms import CreateMaterialForm, EditMaterialForm, ItemForms
from .models import LibraryItem
from .views import duration, workspace

def section_items(package):
    return package.items.select_related("subject").annotate(
        section_name=Coalesce(NullIf("section", Value("")), "subject__name", Value(""))
    )


def item_section(item):
    return item.section or (item.subject.name if item.subject_id else "")


def package_url(package, section):
    items = section_items(package).filter(section_name=section)
    url = reverse("package", args=[package.pk])
    if not items.exists():
        return url
    return url + "?" + urlencode({"section": section})


def append_items(package, rows):
    courses = {course.name.casefold(): course for course in package.owner.subject_set.all()}
    items = []
    for row in rows.cleaned_data:
        if not row:
            continue
        name, quantity = row["name"], row["quantity"]
        course = courses.get(name.casefold())
        for _ in range(quantity):
            items.append(LibraryItem(
                owner_id=package.owner_id, package=package, kind=package.kind,
                position=package.total + len(items) + 1,
                title=name if quantity == 1 else "",
                section=course.name if course else name if quantity > 1 else "",
                subject=course,
            ))
    LibraryItem.objects.bulk_create(items, batch_size=500)
    package.total += len(items)
    package.save(update_fields=["total"])
    return items


@workspace
@transaction.atomic
def index(request, pk=None):
    owned = request.user.libraryitem_set
    posting = request.method == "POST"
    targets = owned.select_for_update() if posting else owned.all()
    package = get_object_or_404(targets, pk=pk, total__isnull=False) if pk else None
    editing = request.GET.get("edit", "")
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
        items = items.annotate(child_seconds=Sum("items__duration_seconds"), child_pages=Sum("items__pages")).order_by("-id")

    listing_url = request.path + "?" + (urlencode({"section": selected}) if selected is not None else "")
    if posting and request.POST.get("action") == "completion":
        item_id = request.POST.get("item", "")
        if not item_id.isdecimal():
            raise Http404
        item = get_object_or_404(targets, pk=item_id, package=package)
        item.done = request.POST.get("done") == "1"
        item.save(update_fields=["done"])
        if request.headers.get("Accept") == "application/json":
            return JsonResponse({"done": item.done})
        return redirect(listing_url)
    edit_form = None
    if editing:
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

    data = request.POST if posting and not editing else None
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

    content = package.items.all() if package else owned.filter(total=None)
    total_seconds = content.aggregate(seconds=Sum("duration_seconds"))["seconds"] or 0
    video_totals = content.filter(kind=LibraryItem.Kind.VIDEO, duration_seconds__isnull=False).values(
        item_name=Coalesce(
            NullIf("section", Value("")), "subject__name", NullIf("title", Value("")), Value("")
        )
    ).annotate(seconds=Sum("duration_seconds")).order_by("item_name")
    return render(request, "library.html", {
        "page": "library", "package": package, "listing": items, "form": form,
        "edit_form": edit_form, "rows": rows, "sections": section_counts,
        "selected": selected, "listing_url": listing_url,
        "total_time": duration(total_seconds),
        "video_totals": [(row["item_name"], duration(row["seconds"])) for row in video_totals],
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
def download(request, pk):
    item = get_object_or_404(request.user.libraryitem_set, pk=pk)
    if not item.handout:
        raise Http404
    try:
        file = item.handout.open("rb")
    except FileNotFoundError:
        raise Http404
    return FileResponse(file, as_attachment=True, filename=item.filename, content_type="application/octet-stream")
