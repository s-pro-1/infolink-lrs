from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import User
from apps.accounts.tests import PASSWORD


class ThemeMarkupTests(TestCase):
    """The look itself is checked in a browser; these guard the markup the CSS and script rely on."""

    def test_every_page_has_theme_script_and_toggle(self):
        for name in ("core:home", "accounts:login", "accounts:register", "core:privacy"):
            html = self.client.get(reverse(name)).content.decode()
            self.assertIn('localStorage.getItem("lr-theme")', html)
            self.assertIn("data-theme-toggle", html)
            self.assertIn('name="color-scheme"', html)

    def test_bubbles_only_on_landing_and_sign_in_pages(self):
        for name in ("core:home", "accounts:login", "accounts:register"):
            self.assertContains(self.client.get(reverse(name)), 'class="lr-bubbles"')
        for name in ("core:about", "core:privacy", "core:acceptable_use"):
            self.assertNotContains(self.client.get(reverse(name)), "lr-bubbles")
        User.objects.create_user("bob", "bob@example.com", PASSWORD)
        self.client.login(username="bob", password=PASSWORD)
        self.assertNotContains(self.client.get(reverse("core:dashboard")), "lr-bubbles")

    def test_bubbles_are_hidden_from_screen_readers(self):
        self.assertContains(self.client.get(reverse("core:home")), 'class="lr-bubbles" aria-hidden="true"')

    def test_stylesheet_has_both_dark_blocks_and_reduced_motion(self):
        from django.contrib.staticfiles import finders
        css = open(finders.find("css/app.css")).read()
        self.assertIn('@media (prefers-color-scheme: dark)', css)
        self.assertIn(':root:not([data-theme="light"])', css)
        self.assertIn(':root[data-theme="dark"]', css)
        self.assertIn("prefers-reduced-motion: reduce", css)

    def test_two_dark_blocks_define_the_same_colours(self):
        import re
        from django.contrib.staticfiles import finders
        css = open(finders.find("css/app.css")).read()
        auto = css.split(":root:not([data-theme=\"light\"]) {")[1].split("}")[0]
        manual = css.split(':root[data-theme="dark"] {')[1].split("}")[0]
        norm = lambda block: sorted(re.findall(r"(--[\w-]+)\s*:\s*([^;]+);", block))
        self.assertEqual(norm(auto), norm(manual))
