from django.core.cache import cache
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from apps.accounts.models import User
from apps.accounts.tests import PASSWORD, reg_data
from apps.accounts.throttle import client_ip


class PolicyTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_policy_pages_are_public_and_linked_in_footer(self):
        for name in ("core:privacy", "core:acceptable_use"):
            r = self.client.get(reverse(name))
            self.assertEqual(r.status_code, 200)
            self.assertContains(r, "Draft")
        self.assertContains(self.client.get(reverse("core:about")), reverse("core:privacy"))

    def test_registration_requires_accepting_the_policies(self):
        data = reg_data()
        del data["accept_policies"]
        r = self.client.post(reverse("accounts:register"), data)
        self.assertEqual(r.status_code, 200)
        self.assertFalse(User.objects.filter(username="selam").exists())
        self.assertContains(r, "Please tick the box")

    def test_acceptance_time_is_recorded(self):
        self.client.post(reverse("accounts:register"), reg_data())
        self.assertIsNotNone(User.objects.get(username="selam").policy_accepted_at)

    def test_register_page_links_to_policies(self):
        r = self.client.get(reverse("accounts:register"))
        self.assertContains(r, "/privacy/")
        self.assertContains(r, "/acceptable-use/")


class RateLimitTests(TestCase):
    def setUp(self):
        cache.clear()

    @override_settings(RATE_LIMITS={"/accounts/register/": (3, 60)})
    def test_registration_attempts_are_limited(self):
        url = reverse("accounts:register")
        codes = [self.client.post(url, reg_data(username=f"u{i}", email=f"u{i}@example.com")).status_code for i in range(5)]
        self.assertEqual(codes[:3], [302, 302, 302])
        self.assertEqual(codes[3:], [429, 429])

    @override_settings(RATE_LIMITS={"/admin/login/": (2, 60)})
    def test_admin_login_is_limited(self):
        for _ in range(2):
            self.assertEqual(self.client.post("/admin/login/", {"username": "x", "password": "y"}).status_code, 200)
        r = self.client.post("/admin/login/", {"username": "x", "password": "y"})
        self.assertEqual(r.status_code, 429)
        self.assertIn("Retry-After", r)

    @override_settings(RATE_LIMITS={"/accounts/password/reset/": (1, 60)})
    def test_password_reset_requests_are_limited(self):
        url = reverse("accounts:password_reset")
        self.client.post(url, {"email": "a@example.com"})
        self.assertEqual(self.client.post(url, {"email": "a@example.com"}).status_code, 429)

    def test_get_requests_are_never_limited(self):
        with override_settings(RATE_LIMITS={"/accounts/register/": (0, 60)}):
            self.assertEqual(self.client.get(reverse("accounts:register")).status_code, 200)

    @override_settings(RATE_LIMITS={"/accounts/register/": (1, 60)})
    def test_limit_is_per_visitor_address(self):
        url = reverse("accounts:register")
        self.client.post(url, reg_data(), REMOTE_ADDR="10.0.0.1")
        self.assertEqual(self.client.post(url, reg_data(username="b", email="b@example.com"),
                                          REMOTE_ADDR="10.0.0.1").status_code, 429)
        self.assertEqual(self.client.post(url, reg_data(username="c", email="c@example.com"),
                                          REMOTE_ADDR="10.0.0.2").status_code, 302)

    @override_settings(TRUSTED_PROXY_COUNT=1)
    def test_client_ip_uses_the_address_added_by_our_proxy_not_a_forged_one(self):
        req = RequestFactory().get("/", HTTP_X_FORWARDED_FOR="6.6.6.6, 203.0.113.9", REMOTE_ADDR="10.1.1.1")
        self.assertEqual(client_ip(req), "203.0.113.9")

    @override_settings(TRUSTED_PROXY_COUNT=0)
    def test_client_ip_ignores_forwarded_header_without_a_proxy(self):
        req = RequestFactory().get("/", HTTP_X_FORWARDED_FOR="6.6.6.6", REMOTE_ADDR="10.1.1.1")
        self.assertEqual(client_ip(req), "10.1.1.1")


class HeaderTests(TestCase):
    def test_security_headers(self):
        r = self.client.get(reverse("core:home"))
        self.assertEqual(r["X-Frame-Options"], "DENY")
        self.assertEqual(r["X-Content-Type-Options"], "nosniff")
        self.assertEqual(r["Referrer-Policy"], "strict-origin-when-cross-origin")
        self.assertIn("camera=()", r["Permissions-Policy"])

    def test_session_cookie_flags(self):
        User.objects.create_user("bob", "bob@example.com", PASSWORD)
        r = self.client.post(reverse("accounts:login"), {"username": "bob", "password": PASSWORD})
        cookie = r.cookies["sessionid"]
        self.assertTrue(cookie["httponly"])
        self.assertEqual(cookie["samesite"], "Lax")
