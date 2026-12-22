from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db.models import Q
from django.utils import timezone

from apps.accounts.models import User
from apps.notifications import services as notifications
from apps.notifications.models import Notification


class Command(BaseCommand):
    help = ("End class representative access that has run out and remind reps whose access ends soon. "
            "Run once a day (it is safe to run more often).")

    def handle(self, *args, **opts):
        today = timezone.localdate()
        ended = 0
        for u in User.objects.filter(is_class_rep=True, rep_until__lt=today):
            u.is_class_rep, u.rep_until, u.rep_reminded = False, None, False
            u.save(update_fields=["is_class_rep", "rep_until", "rep_reminded"])
            notifications.notify(u, Notification.Kind.ACCOUNT, "Your upload access has ended",
                                 "Ask your department moderator to renew it: Dashboard, Request upload access.",
                                 "/accounts/upload-access/")
            ended += 1
        from django.conf import settings
        soon = today + timedelta(days=settings.CLASS_REP_RENEW_WINDOW_DAYS)
        reminded = 0
        for u in User.objects.filter(is_class_rep=True, rep_reminded=False, rep_until__lte=soon, rep_until__gte=today):
            notifications.notify(u, Notification.Kind.ACCOUNT, "Your upload access ends soon",
                                 f"It ends on {u.rep_until:%d %b %Y}. You can request renewal from your dashboard.",
                                 "/accounts/upload-access/")
            User.objects.filter(pk=u.pk).update(rep_reminded=True)
            reminded += 1
        self.stdout.write(f"Ended {ended} expired access(es), sent {reminded} reminder(s).")
