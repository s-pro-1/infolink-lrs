"""Create the first administrator from environment variables, safely and only once.

Used on hosts where there is no terminal (for example Render's free plan):
set DJANGO_SUPERUSER_USERNAME and DJANGO_SUPERUSER_PASSWORD (DJANGO_SUPERUSER_EMAIL is optional) for the
first deploy, then DELETE the password variable. Running it again does nothing: it never
changes an existing account or its password.
"""
import os

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Create the first administrator from DJANGO_SUPERUSER_* variables (does nothing if they are unset or the user exists)."

    def handle(self, *args, **options):
        username = os.environ.get("DJANGO_SUPERUSER_USERNAME", "").strip()
        email = os.environ.get("DJANGO_SUPERUSER_EMAIL", "").strip()
        password = os.environ.get("DJANGO_SUPERUSER_PASSWORD", "")
        if not (username and password):
            self.stdout.write("ensure_admin: DJANGO_SUPERUSER_* not all set; nothing to do.")
            return
        User = get_user_model()
        if User.objects.filter(username__iexact=username).exists():
            self.stdout.write(f"ensure_admin: user '{username}' already exists; left unchanged.")
            return
        if email and User.objects.filter(email__iexact=email).exists():
            raise CommandError("That e-mail address already belongs to another account.")
        try:
            validate_password(password, User(username=username, email=email))
        except ValidationError as exc:
            raise CommandError("The administrator password is too weak: " + " ".join(exc.messages)) from exc
        user = User.objects.create_superuser(username=username, email=email, password=password)
        user.is_verified = True
        user.save(update_fields=["is_verified"])
        self.stdout.write(self.style.SUCCESS(
            f"ensure_admin: administrator '{username}' created. Remove DJANGO_SUPERUSER_PASSWORD from the host's settings now."))
