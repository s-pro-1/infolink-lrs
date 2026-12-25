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

    def test_book_only_on_landing_and_wall_only_on_sign_in_pages(self):
        home = self.client.get(reverse("core:home"))
        self.assertContains(home, 'class="lr-bookwrap" aria-hidden="true"')
        self.assertContains(home, "lr-shelf-track")
        self.assertNotContains(home, "lr-wall")
        for name in ("accounts:login", "accounts:register"):
            page = self.client.get(reverse(name))
            self.assertContains(page, 'class="lr-wall" aria-hidden="true"')
            self.assertContains(page, "lr-authstrip")
            self.assertNotContains(page, "lr-bookwrap")
        for name in ("core:about", "core:privacy", "core:acceptable_use"):
            page = self.client.get(reverse(name))
            for marker in ("lr-bookwrap", "lr-wall", "lr-shelf-track"):
                self.assertNotContains(page, marker)
        User.objects.create_user("bob", "bob@example.com", PASSWORD)
        self.client.login(username="bob", password=PASSWORD)
        dash = self.client.get(reverse("core:dashboard"))
        # Since Increment 5.8 Home has a small shelf (lr-roomshelf), but never the big book or the wall.
        for marker in ("lr-bookwrap", "lr-wall"):
            self.assertNotContains(dash, marker)

    def test_landing_keeps_real_headings_and_calls_to_action(self):
        home = self.client.get(reverse("core:home"))
        self.assertContains(home, "<h1>")
        self.assertContains(home, reverse("accounts:register"))
        self.assertContains(home, reverse("accounts:login"))
        self.assertContains(home, "How it works")

    def test_decorative_art_has_no_readable_text_for_screen_readers(self):
        html = self.client.get(reverse("core:home")).content.decode()
        # the book and the shelf are hidden from assistive technology
        self.assertEqual(html.count('class="lr-bookwrap" aria-hidden="true"'), 1)
        self.assertIn('class="lr-shelf" aria-hidden="true"', html)

    def test_all_book_animations_are_defined(self):
        from django.contrib.staticfiles import finders
        css = open(finders.find("css/app.css")).read()
        for name in ("lr-leaf-1", "lr-leaf-2", "lr-leaf-3", "lr-sway", "lr-drift", "lr-up"):
            self.assertIn("@keyframes " + name, css)
        for cls in ("n1", "n2", "n3"):  # each leaf has the class that selects its animation
            self.assertIn(".lr-leaf." + cls, css)
            self.assertIn("lr-leaf " + cls, self.client.get(reverse("core:home")).content.decode())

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


class LoggedInLookTests(TestCase):
    def test_home_has_a_hidden_reading_room_shelf_and_one_h1(self):
        user = User.objects.create_user("reader", "reader@example.com", PASSWORD, is_verified=True)
        self.client.force_login(user)
        html = self.client.get(reverse("core:dashboard")).content.decode()
        self.assertIn('class="lr-roomshelf" aria-hidden="true"', html)
        self.assertEqual(html.count("<h1"), 1)
        self.assertIn("Hello, reader", html)

    def test_shelf_art_is_only_on_home_not_on_other_pages(self):
        user = User.objects.create_user("reader2", "reader2@example.com", PASSWORD, is_verified=True)
        self.client.force_login(user)
        self.assertNotContains(self.client.get(reverse("resources:browse")), "lr-roomshelf")


class Increment59LookTests(TestCase):
    """Parts taken from the other design: avatar, course spines, bookmark Save, footer."""

    def _student(self, name):
        user = User.objects.create_user(name, f"{name}@example.com", PASSWORD, is_verified=True)
        self.client.force_login(user)
        return user

    def test_account_menu_shows_avatar_with_first_letter(self):
        self._student("zelalem")
        html = self.client.get(reverse("core:dashboard")).content.decode()
        self.assertIn('<span class="lr-avatar" aria-hidden="true">Z</span>', html)

    def test_course_spines_replace_generic_shelf_only_when_student_has_courses(self):
        from apps.academics.models import Campus, Course, Department, StudentCourseEnrollment

        user = self._student("withcourse")
        # No courses yet: the drifting shelf stays.
        html = self.client.get(reverse("core:dashboard")).content.decode()
        self.assertIn("lr-roomshelf", html)
        self.assertNotIn("lr-cbbook", html)
        dept = Department.objects.create(campus=Campus.objects.create(name="Spine campus"), name="Spine dept")
        course = Course.objects.create(department=dept, code="SP101", title="Spines", level=1)
        StudentCourseEnrollment.objects.create(student=user, course=course)
        html = self.client.get(reverse("core:dashboard")).content.decode()
        self.assertIn('class="lr-coursebooks" aria-hidden="true"', html)
        self.assertIn("<b>SP101</b>", html)
        self.assertNotIn("lr-roomshelf", html)

    def test_footer_is_on_every_page_with_its_links(self):
        html = self.client.get(reverse("core:privacy")).content.decode()
        self.assertIn('<footer class="lr-footer">', html)
        self.assertIn(reverse("core:about"), html)
