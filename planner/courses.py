from django.contrib.auth.models import User


def library_course(owner, name):
    """Reuse a course in this workspace, including differently cased names.

    Call inside a transaction; the owner lock also serializes course creation
    with plan editing and concurrent library submissions.
    """
    User.objects.select_for_update().get(pk=owner.pk)
    for course in owner.subject_set.all():
        if course.name.casefold() == name.casefold():
            return course
    return owner.subject_set.create(name=name)
