import re

import jdatetime
from django import forms
from django.contrib.auth.models import User
from django.utils.translation import gettext_lazy as _
from django.utils import timezone
from .models import LibraryGroup, LibraryItem, StudyProfile, Subject, Task


class ProfileForm(forms.ModelForm):
    class Meta:
        model = StudyProfile
        fields = ["purpose", "goal"]
        labels = {
            "purpose": _("Why are you using Everleaf?"),
            "goal": _("What would you like to achieve?"),
        }
        widgets = {
            "purpose": forms.TextInput(attrs={"placeholder": _("What brings you here?")}),
            "goal": forms.Textarea(attrs={"rows": 2, "placeholder": _("Describe the result you want to reach.")}),
        }


class CourseFormSet(forms.BaseInlineFormSet):
    def add_fields(self, form, index):
        super().add_fields(form, index)
        form.fields["id"].queryset = self.get_queryset()

    def clean(self):
        super().clean()
        if any(self.errors):
            return
        seen = set()
        for form in self.forms:
            if not form.cleaned_data:
                continue
            if form.cleaned_data.get("DELETE"):
                course = form.instance
                if course.pk and (course.task_set.exists() or course.session_set.exists() or course.libraryitem_set.exists()):
                    raise forms.ValidationError(_("Courses with tasks, study sessions or library items cannot be removed."))
                continue
            name = form.cleaned_data["name"].casefold()
            if name in seen:
                raise forms.ValidationError(_("Give each course a different name."))
            seen.add(name)


CourseForms = forms.inlineformset_factory(
    User, Subject, fields=("name", "focus"), formset=CourseFormSet,
    extra=0, min_num=1, validate_min=True, can_delete=True,
    labels={"name": _("Course name"), "focus": _("Focus or topics (optional)")},
)


class ShamsiDayForm(forms.Form):
    shamsi_day = forms.CharField(label="تاریخ شمسی")

    def clean_shamsi_day(self):
        value = self.cleaned_data["shamsi_day"]
        if re.fullmatch(r"\d{4}/\d{1,2}/\d{1,2}", value):
            try:
                return jdatetime.date(*map(int, value.split("/"))).togregorian()
            except (ValueError, OverflowError):
                pass
        raise forms.ValidationError(_("Enter a valid Shamsi date in YYYY/MM/DD format."))


class CompletionDateForm(forms.Form):
    completion_date = forms.DateField(
        label=_("Completion date"),
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["completion_date"].widget.attrs["max"] = timezone.localdate().isoformat()

    def clean_completion_date(self):
        day = self.cleaned_data["completion_date"]
        if day > timezone.localdate():
            raise forms.ValidationError(_("Completion date cannot be in the future."))
        return day


class OwnedSubjectForm:
    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["subject"].queryset = user.subject_set.all()


class TaskForm(OwnedSubjectForm, forms.ModelForm):
    minutes = forms.IntegerField(min_value=1, max_value=1440)

    class Meta:
        model = Task
        fields = ["subject", "title", "day", "minutes"]


class CreateMaterialForm(forms.ModelForm):
    format = forms.ChoiceField(label=_("Format"), choices=[("single", _("Single")), ("package", _("Package"))])
    title = forms.CharField(label=_("Title"), max_length=160)

    class Meta:
        model = LibraryItem
        fields = ["kind", "format", "title"]
        labels = {"kind": _("Content type")}


class PackageRow(forms.Form):
    name = forms.CharField(max_length=100, label=_("Course, chapter or item"),
                           widget=forms.TextInput(attrs={"list": "course-names", "dir": "auto"}))
    quantity = forms.IntegerField(label=_("Quantity"), initial=1, min_value=1, max_value=10000)
    add_to_courses = forms.BooleanField(label=_("Add to courses"), required=False)

    def clean(self):
        data = super().clean()
        if data.get("add_to_courses") and len(data.get("name", "")) > 90:
            self.add_error("name", _("Course names must be 90 characters or fewer."))
        return data


class PackageRows(forms.BaseFormSet):
    def __init__(self, *args, existing=0, **kwargs):
        super().__init__(*args, **kwargs)
        self.existing = existing

    def clean(self):
        if any(self.errors):
            return
        total = sum(form.cleaned_data.get("quantity", 0) for form in self.forms)
        if total + self.existing > 10000:
            raise forms.ValidationError(_("A package can contain up to 10,000 items."))


ItemForms = forms.formset_factory(PackageRow, formset=PackageRows, extra=0, min_num=1, validate_min=True)


class EditPackageItemForm(PackageRow):
    def __init__(self, *args, package, items, section_names, **kwargs):
        self.package = package
        self.items = items
        self.section_names = section_names
        self.course = next((item.subject for item in items if item.subject_id), None)
        super().__init__(*args, **kwargs)

    def clean(self):
        data = super().clean()
        name = data.get("name", "")
        if self.course and len(name) > 90:
            self.add_error("name", _("Course names must be 90 characters or fewer."))
        if any(name.casefold() == section.casefold() for section in self.section_names):
            self.add_error("name", _("Another item in this package already has this name."))
        if self.course and any(
            course.name.casefold() == name.casefold()
            for course in self.package.owner.subject_set.exclude(pk=self.course.pk)
        ):
            self.add_error("name", _("Another course already has this name. Choose a different name."))
        if self.package.total - len(self.items) + data.get("quantity", 0) > 10000:
            self.add_error("quantity", _("A package can contain up to 10,000 items."))
        return data


class DurationWidget(forms.MultiWidget):
    template_name = "duration_input.html"

    def __init__(self, attrs=None):
        widgets = {
            name: forms.NumberInput(attrs={
                "min": 0, "step": 1, "placeholder": "00", "aria-label": label,
                **({"max": 59} if name != "hours" else {}),
            })
            for name, label in (("hours", _("Hours")), ("minutes", _("Minutes")), ("seconds", _("Seconds")))
        }
        super().__init__(widgets, attrs)

    def decompress(self, value):
        if value is None:
            return [None, None, None]
        hours, remainder = divmod(int(value), 3600)
        minutes, seconds = divmod(remainder, 60)
        return [hours, minutes, seconds]


class DurationField(forms.MultiValueField):
    widget = DurationWidget

    def __init__(self, **kwargs):
        super().__init__(fields=(
            forms.IntegerField(min_value=0, required=False),
            forms.IntegerField(min_value=0, max_value=59, required=False),
            forms.IntegerField(min_value=0, max_value=59, required=False),
        ), require_all_fields=False, required=False, **kwargs)

    def compress(self, values):
        if not values:
            return None
        hours, minutes, seconds = (value or 0 for value in values)
        total = hours * 3600 + minutes * 60 + seconds
        if total == 0:
            raise forms.ValidationError(_("Enter a duration greater than zero."))
        return total


class EditMaterialForm(forms.ModelForm):
    duration_seconds = DurationField(label=_("Duration"), help_text=_("Hours : minutes : seconds"))

    class Meta:
        model = LibraryItem
        fields = ["title", "note", "duration_seconds", "playback_speed"]
        labels = {"title": _("Title"), "note": _("Notes"), "playback_speed": _("Playback speed")}
        help_texts = {"playback_speed": _("Study time is the video duration divided by playback speed.")}
        widgets = {"note": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        names = ("title", "note") if self.instance.total is not None else ("duration_seconds",)
        if self.instance.total is None and self.instance.done and self.instance.kind == LibraryItem.Kind.VIDEO:
            names += ("playback_speed",)
        self.fields = {name: self.fields[name] for name in names}


class PlaybackSpeedForm(forms.ModelForm):
    class Meta:
        model = LibraryItem
        fields = ["playback_speed"]
        labels = {"playback_speed": _("Playback speed")}


class GroupItemsField(forms.ModelMultipleChoiceField):
    def label_from_instance(self, item):
        if item.package_id:
            return _("Item %(number)s") % {"number": item.display_number}
        return item.title or _("Item %(number)s") % {"number": item.pk}


class LibraryGroupForm(forms.ModelForm):
    members = GroupItemsField(queryset=LibraryItem.objects.none(), label=_("Items"),
                              required=False, widget=forms.CheckboxSelectMultiple)
    remove_file = forms.BooleanField(label=_("Remove handout"), required=False)

    class Meta:
        model = LibraryGroup
        fields = ["name", "note", "handout", "remove_file", "members"]
        labels = {"name": _("Group name"), "note": _("Notes"), "handout": _("Handwritten notes")}
        widgets = {"note": forms.Textarea(attrs={"rows": 3}), "handout": forms.FileInput()}

    def __init__(self, *args, items, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["members"].queryset = items.filter(total=None)
        self.order_fields(["name", "members", "note", "handout", "remove_file"])
        if self.instance.pk:
            self.initial["members"] = self.instance.items.values_list("pk", flat=True)
        if not self.instance.handout:
            del self.fields["remove_file"]

    def clean_handout(self):
        file = self.cleaned_data["handout"]
        if "handout" in self.files and file.size > 20 * 1024 * 1024:
            raise forms.ValidationError(_("Choose a file up to 20 MB."))
        return file

    def clean(self):
        data = super().clean()
        if data.get("remove_file") and "handout" not in self.files:
            data["handout"] = False
        return data

    def save(self):
        group = super().save()
        members = self.cleaned_data["members"]
        group.items.exclude(pk__in=members.values("pk")).update(group=None)
        members.update(group=group)
        return group

