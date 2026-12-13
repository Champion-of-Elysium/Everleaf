from django import template
from django.template.defaultfilters import date as format_date
from django.utils import timezone
from django.utils.translation import get_language
import jdatetime
from planner.translation import translate_line

register = template.Library()
DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


@register.filter
def local_text(value):
    language = get_language()
    return "\n".join(translate_line(line.strip(), language) for line in value.split("\n"))


@register.filter
def digits(value):
    if value is None:
        return ""
    return str(value).translate(DIGITS) if get_language() == "fa" else value


@register.filter
def duration_clock(value):
    if value is None:
        return ""
    hours, remainder = divmod(int(value), 3600)
    minutes, seconds = divmod(remainder, 60)
    return digits(f"{hours:02}:{minutes:02}:{seconds:02}")


@register.filter
def plan_date(value, style):
    if style == "session":
        value = timezone.localtime(value)
    if get_language() != "fa":
        formats = {"full": "l, F j, Y", "session": "M j, H:i", "input": "Y-m-d"}
        return format_date(value, formats[style])
    if style == "session":
        day = jdatetime.date.fromgregorian(date=value.date(), locale=jdatetime.FA_LOCALE)
        return digits(f"{day.day} {day.strftime('%B')} {day.year}، {value:%H:%M}")
    day = jdatetime.date.fromgregorian(date=value, locale=jdatetime.FA_LOCALE)
    return digits(day.strftime("%Y/%m/%d" if style == "input" else "%A، %d %B %Y"))
