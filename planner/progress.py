from django.db.models import Min, Q, Sum, Value
from django.db.models.functions import Coalesce, NullIf


def duration_totals(prefix=""):
    return {
        "overall_seconds": Sum(f"{prefix}duration_seconds", default=0),
        "progressed_seconds": Sum(
            f"{prefix}duration_seconds", filter=Q(**{f"{prefix}done": True}), default=0,
        ),
    }


def package_overview(user):
    packages = list(user.libraryitem_set.filter(total__isnull=False).order_by("-id"))
    by_id = {package.pk: package for package in packages}
    for package in packages:
        package.overall_seconds = package.progressed_seconds = 0
        package.groups = []
    groups = user.libraryitem_set.filter(package__isnull=False, total__isnull=True).annotate(
        section_name=Coalesce(NullIf("section", Value("")), "subject__name", NullIf("title", Value("")), Value("")),
    ).annotate(
        item_name=Coalesce(NullIf("section_name", Value("")), NullIf("title", Value("")), Value("")),
    ).values("package_id", "section_name", "item_name").annotate(
        **duration_totals(), first=Min("position"),
    ).order_by("package_id", "first")
    for group in groups:
        package = by_id.get(group["package_id"])
        if package is not None:
            package.groups.append(group)
            package.overall_seconds += group["overall_seconds"]
            package.progressed_seconds += group["progressed_seconds"]
    return packages
