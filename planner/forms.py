import re

import jdatetime
from django import forms
from django.contrib.auth.models import User
from django.utils.translation import gettext_lazy as _
from .models import StudyProfile, Task, Subject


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
                if course.pk and (course.task_set.exists() or course.session_set.exists() or course.video_set.exists()):
                    raise forms.ValidationError(_("Courses with tasks, study sessions or videos cannot be removed."))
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


class VideoForm(OwnedSubjectForm, forms.Form):
    subject = forms.ModelChoiceField(Subject.objects.none())
    title = forms.CharField(max_length=80)
    count = forms.IntegerField(min_value=1, max_value=250)
    durations = forms.CharField(max_length=1500)

    def clean(self):
        data = super().clean()
        if "durations" in data and "count" in data:
            try:
                minutes = [int(x.strip()) for x in data["durations"].replace("،", ",").split(",")]
                if len(minutes) != data["count"] or any(x < 1 or x > 1440 for x in minutes):
                    raise ValueError
            except ValueError:
                raise forms.ValidationError(_("Enter one duration of 1–1440 minutes per video, separated by commas."))
            data["minutes"] = minutes
        return data

