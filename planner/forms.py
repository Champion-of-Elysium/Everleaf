import re

import jdatetime
from django import forms
from django.contrib.auth.models import User
from django.utils.translation import gettext_lazy as _
from .models import LibraryItem, StudyProfile, Subject, Task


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
        fields = ["kind", "format", "title", "note"]
        labels = {"kind": _("Content type"), "note": _("Notes")}
        widgets = {"note": forms.Textarea(attrs={"rows": 3})}


class PackageRow(forms.Form):
    name = forms.CharField(max_length=100, label=_("Course, chapter or item"),
                           widget=forms.TextInput(attrs={"list": "course-names", "dir": "auto"}))
    quantity = forms.IntegerField(label=_("Quantity"), initial=1, min_value=1, max_value=10000)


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
    section = forms.CharField(
        label=_("Course or section"), max_length=100, required=False,
        help_text=_("Choose a course or enter a section name."),
        widget=forms.TextInput(attrs={"list": "course-names", "dir": "auto"}),
    )
    duration_seconds = DurationField(label=_("Duration"), help_text=_("Hours : minutes : seconds"))
    pages = forms.IntegerField(label=_("Pages"), min_value=1, required=False)

    class Meta:
        model = LibraryItem
        fields = ["kind", "title", "section", "duration_seconds", "pages", "note", "handout"]
        labels = {
            "kind": _("Content type"), "title": _("Title"),
            "note": _("Notes"), "handout": _("Handout"),
        }
        widgets = {
            "note": forms.Textarea(attrs={"rows": 3}),
            "handout": forms.FileInput(),
        }

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.courses = {course.name.casefold(): course for course in user.subject_set.all()}
        item = self.instance
        if item.total is not None:
            self.fields = {name: self.fields[name] for name in ("title", "note")}
            return
        self.initial["section"] = item.section or (item.subject.name if item.subject_id else "")
        self.fields["title"].required = not item.package_id
        if item.package_id:
            for name in ("kind", "title", "section"):
                del self.fields[name]
        if item.handout:
            self.fields["remove_file"] = forms.BooleanField(label=_("Remove handout"), required=False)

    def clean_section(self):
        name = self.cleaned_data["section"]
        self.instance.subject = self.courses.get(name.casefold())
        return self.instance.subject.name if self.instance.subject else name

    def clean_handout(self):
        file = self.cleaned_data["handout"]
        if "handout" in self.files and file.size > 20 * 1024 * 1024:
            raise forms.ValidationError(_("Choose a file up to 20 MB."))
        return file

    def clean(self):
        data = super().clean()
        if self.instance.total is not None:
            return data
        kind = data.get("kind", self.instance.kind)
        if kind in (LibraryItem.Kind.VIDEO, LibraryItem.Kind.AUDIO):
            data["pages"] = None
        elif kind in (LibraryItem.Kind.BOOK, LibraryItem.Kind.DOCUMENT):
            data["duration_seconds"] = None
        if data.get("remove_file") and "handout" not in self.files:
            data["handout"] = False
        return data

