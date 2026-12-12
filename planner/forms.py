from django import forms
from .models import Task, Subject


class TaskForm(forms.ModelForm):
    minutes = forms.IntegerField(min_value=1, max_value=1440)

    class Meta:
        model = Task
        fields = ["subject", "title", "day", "minutes"]


class VideoForm(forms.Form):
    subject = forms.ModelChoiceField(Subject.objects.all())
    title = forms.CharField(max_length=80)
    count = forms.IntegerField(min_value=1, max_value=250)
    durations = forms.CharField(max_length=1500)

    def clean(self):
        data = super().clean()
        if "durations" in data and "count" in data:
            try:
                minutes = [int(x.strip()) for x in data["durations"].split(",")]
                if len(minutes) != data["count"] or any(x < 1 or x > 1440 for x in minutes):
                    raise ValueError
            except ValueError:
                raise forms.ValidationError("Enter one duration of 1–1440 minutes per video, separated by commas.")
            data["minutes"] = minutes
        return data

