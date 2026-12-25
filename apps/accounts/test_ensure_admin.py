from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from apps.accounts.models import User

GOOD = {"DJANGO_SUPERUSER_USERNAME": "boss", "DJANGO_SUPERUSER_EMAIL": "boss@example.org",
        "DJANGO_SUPERUSER_PASSWORD": "A-long-unusual-passphrase-42"}


def run(env):
    out = StringIO()
    with mock.patch.dict("os.environ", env, clear=False):
        call_command("ensure_admin", stdout=out)
    return out.getvalue()


class EnsureAdminTests(TestCase):
    def test_does_nothing_without_variables(self):
        with mock.patch.dict("os.environ", {}, clear=True):
            out = StringIO()
            call_command("ensure_admin", stdout=out)
        self.assertIn("nothing to do", out.getvalue())
        self.assertFalse(User.objects.exists())

    def test_creates_an_administrator_once_and_never_changes_it(self):
        run(GOOD)
        boss = User.objects.get(username="boss")
        self.assertTrue(boss.is_superuser and boss.is_staff and boss.is_verified)
        self.assertEqual(boss.role, User.Role.ADMIN)
        old_hash = boss.password
        out = run({**GOOD, "DJANGO_SUPERUSER_PASSWORD": "Another-passphrase-99"})
        self.assertIn("already exists", out)
        boss.refresh_from_db()
        self.assertEqual(boss.password, old_hash)

    def test_weak_password_is_refused(self):
        with self.assertRaises(CommandError):
            run({**GOOD, "DJANGO_SUPERUSER_PASSWORD": "12345678"})
        self.assertFalse(User.objects.exists())

    def test_email_of_another_account_is_refused(self):
        User.objects.create_user("other", "boss@example.org", "x-Long-pass-123")
        with self.assertRaises(CommandError):
            run(GOOD)

    def test_email_is_optional_for_the_administrator(self):
        env = {k: v for k, v in GOOD.items() if k != "DJANGO_SUPERUSER_EMAIL"}
        run(env)
        boss = User.objects.get(username="boss")
        self.assertTrue(boss.is_superuser)
        self.assertEqual(boss.email, "")
