"""Creating notifications. Other apps call these; nothing here talks to the web."""
from django.urls import reverse

from apps.accounts.models import User

from .models import Announcement, Notification


def _resource_url(resource):
    return reverse("resources:detail", args=[resource.pk])


def notify(user, kind, title, message="", url=""):
    return Notification.objects.create(user=user, kind=kind, title=title[:200], message=message[:500], url=url)


def resource_approved(resource):
    """Tell the uploader, and tell students enrolled in the course that something new exists."""
    url = _resource_url(resource)
    notify(resource.uploader, Notification.Kind.APPROVED, f"Approved: {resource.title}",
           "Your material passed review and is now visible to students.", url)
    enrolled = (User.objects.filter(is_active=True, role=User.Role.STUDENT,
                                    enrollments__course=resource.course)
                .exclude(pk=resource.uploader_id).distinct())
    Notification.objects.bulk_create([
        Notification(user=u, kind=Notification.Kind.NEW_RELEVANT,
                     title=f"New for {resource.course.code}: {resource.title}",
                     message=f"{resource.category.name} added to a course you take.", url=url)
        for u in enrolled])


def resource_rejected(resource, reason):
    notify(resource.uploader, Notification.Kind.REJECTED, f"Not approved: {resource.title}",
           f"Reason: {reason}", _resource_url(resource))


def resource_quarantined(resource):
    notify(resource.uploader, Notification.Kind.REJECTED, f"Not accepted: {resource.title}",
           "The file failed the automatic security scan and was removed.", _resource_url(resource))


def send_announcement(announcement):
    users = User.objects.filter(is_active=True)
    if announcement.audience == Announcement.Audience.STUDENTS:
        users = users.filter(role=User.Role.STUDENT)
    elif announcement.audience == Announcement.Audience.LECTURERS:
        users = users.filter(role=User.Role.LECTURER)
    made = Notification.objects.bulk_create([
        Notification(user=u, kind=Notification.Kind.ANNOUNCEMENT, title=announcement.title,
                     message=announcement.message) for u in users])
    announcement.sent_count = len(made)
    announcement.save(update_fields=["sent_count"])
    return len(made)


def unread_count(user):
    return Notification.objects.filter(user=user, is_read=False).count()


def mark_all_read(user):
    return Notification.objects.filter(user=user, is_read=False).update(is_read=True)
