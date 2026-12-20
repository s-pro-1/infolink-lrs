from django.core.management.base import BaseCommand

from apps.recommendations import tracking


class Command(BaseCommand):
    help = "Delete recommendation impressions/clicks/views older than INTERACTION_RETENTION_DAYS."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=None)

    def handle(self, *args, **opts):
        n = tracking.purge_old(opts["days"])
        self.stdout.write(f"Deleted {n} old interaction row(s).")
