from datetime import timedelta
from io import StringIO

from django.core.management import call_command
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts import user_admin as ua
from apps.accounts.models import StudentProfile, UploadRequest, User
from apps.accounts.test_management import ManageFixture
from apps.notifications.models import Notification
from apps.resources.tests import PW


def today():
    return timezone.localdate()


class RepLifecycleTests(ManageFixture):
    def student(self, name, section="Y3S1", dept=None):
        u = User.objects.create_user(name, f"{name}@e.com", PW, is_verified=True)
        StudentProfile.objects.create(user=u, department=dept or self.dept, student_id=f"ID-{name}", section=section)
        return u

    def make_rep(self, name, section="Y3S1", days=100):
        u = self.student(name, section)
        u.is_class_rep, u.rep_until = True, today() + timedelta(days=days)
        u.save()
        return u

    def request_for(self, user):
        return ua.request_upload_access(user, f"ID-{user.username}", user.student_profile.section, "")

    # ---- expiry
    def test_approval_sets_an_end_date(self):
        u = self.student("new1")
        ua.approve_request(self.request_for(u), self.cs_mod)
        u.refresh_from_db()
        self.assertEqual(u.rep_until, today() + timedelta(days=365))
        self.assertTrue(u.can_upload)
        self.assertTrue(Notification.objects.filter(user=u, message__contains="until").exists())

    @override_settings(CLASS_REP_VALID_DAYS=30)
    def test_validity_length_is_configurable(self):
        u = self.student("new2")
        ua.approve_request(self.request_for(u), self.cs_mod)
        u.refresh_from_db()
        self.assertEqual(u.rep_until, today() + timedelta(days=30))

    def test_expired_rep_cannot_upload_even_before_the_daily_job_runs(self):
        u = self.make_rep("old1", days=-1)
        self.assertTrue(u.is_class_rep)
        self.assertFalse(u.can_upload)
        self.client.force_login(u)
        self.assertRedirects(self.client.get(reverse("resources:upload")), reverse("core:dashboard"))

    def test_rep_without_end_date_keeps_access(self):
        self.assertTrue(self.alice.can_upload)  # set by fixture/admin, no expiry

    # ---- renewal
    def test_renewal_only_inside_the_window_or_after_expiry(self):
        far = self.make_rep("far", days=200)
        with self.assertRaises(ua.ManageError):
            self.request_for(far)
        near = self.make_rep("near", days=10)
        self.assertTrue(near.renewal_due)
        self.request_for(near)
        gone = self.make_rep("gone", days=-5)
        self.request_for(gone)

    def test_approving_a_renewal_extends_access_and_does_not_count_the_rep_twice(self):
        a, b = self.make_rep("ra", days=5), self.make_rep("rb", days=100)  # section is full (2)
        ua.approve_request(self.request_for(a), self.cs_mod)               # renewal of an existing rep
        a.refresh_from_db()
        self.assertGreater(a.rep_until, today() + timedelta(days=300))
        self.assertTrue(ua.current_reps(self.dept.pk, "Y3S1").filter(pk=b.pk).exists())

    def test_dashboard_offers_renewal_near_the_end(self):
        u = self.make_rep("dash", days=10)
        self.client.force_login(u)
        self.assertContains(self.client.get(reverse("core:dashboard")), "Request renewal")
        far = self.make_rep("dash2", days=200)
        self.client.force_login(far)
        self.assertNotContains(self.client.get(reverse("core:dashboard")), "Request renewal")

    # ---- limit and replacement
    def test_section_limit_blocks_a_third_rep_until_one_is_replaced(self):
        old1, old2 = self.make_rep("o1"), self.make_rep("o2")
        newbie = self.student("nb")
        req = self.request_for(newbie)
        with self.assertRaises(ua.ManageError) as ctx:
            ua.approve_request(req, self.cs_mod)
        self.assertIn("maximum 2", str(ctx.exception))
        newbie.refresh_from_db()
        self.assertFalse(newbie.is_class_rep)
        ua.approve_request(req, self.cs_mod, replace_ids=[old1.pk])
        for u in (old1, old2, newbie):
            u.refresh_from_db()
        self.assertFalse(old1.is_class_rep or old1.can_upload)
        self.assertTrue(old2.can_upload and newbie.can_upload)

    def test_replaced_rep_is_notified_and_audited(self):
        from apps.core.models import AuditLog
        old1, _ = self.make_rep("p1"), self.make_rep("p2")
        newbie = self.student("nb2")
        ua.approve_request(self.request_for(newbie), self.cs_mod, [old1.pk])
        self.assertTrue(Notification.objects.filter(user=old1, title__contains="handed over").exists())
        self.assertTrue(AuditLog.objects.filter(action="account.replace_rep").exists())

    def test_cannot_replace_someone_from_another_section_or_a_non_rep(self):
        other = self.make_rep("x1", section="Y3S2")
        plain = self.student("plain")
        newbie = self.student("nb3")
        req = self.request_for(newbie)
        for bad in (other.pk, plain.pk, 999999):
            with self.assertRaises(ua.ManageError):
                ua.approve_request(req, self.cs_mod, [bad])
        self.assertTrue(other.is_class_rep)

    def test_limit_is_per_section_and_ignores_case_and_spaces(self):
        self.make_rep("s1", section="Y3S1"), self.make_rep("s2", section="y3s1")  # different capitals
        newbie = self.student("nb4", section="Y3S2")
        ua.approve_request(self.request_for(newbie), self.cs_mod)  # different section: fine
        same = self.student("nb5", section="Y3S1")
        # a request typed with extra spaces is trimmed when saved, so it lands in the same section
        req = ua.request_upload_access(same, "ID-nb5", "  Y3S1  ", "")
        with self.assertRaises(ua.ManageError):
            ua.approve_request(req, self.cs_mod)

    @override_settings(CLASS_REP_MAX_PER_SECTION=1)
    def test_limit_is_configurable(self):
        self.make_rep("only")
        with self.assertRaises(ua.ManageError):
            ua.approve_request(self.request_for(self.student("two")), self.cs_mod)

    def test_expired_reps_do_not_count_towards_the_limit(self):
        self.make_rep("e1", days=-3), self.make_rep("e2", days=-3)
        ua.approve_request(self.request_for(self.student("fresh1")), self.cs_mod)

    def test_manage_page_shows_current_reps_and_replaces_via_post(self):
        old1, _ = self.make_rep("v1"), self.make_rep("v2")
        newbie = self.student("nb6")
        req = self.request_for(newbie)
        self.client.force_login(self.cs_mod)
        page = self.client.get(reverse("accounts:manage_detail", args=[newbie.pk]))
        self.assertContains(page, "Replace v1")
        self.assertContains(page, "Choose who this student replaces")
        self.client.post(reverse("accounts:manage_action", args=[newbie.pk]),
                         {"action": "approve_request", "request_id": req.pk, "replace": [old1.pk]})
        newbie.refresh_from_db(); old1.refresh_from_db()
        self.assertTrue(newbie.is_class_rep)
        self.assertFalse(old1.is_class_rep)

    def test_revoking_clears_the_end_date(self):
        u = self.make_rep("rv")
        ua.revoke_class_rep(u, self.cs_mod)
        u.refresh_from_db()
        self.assertEqual((u.is_class_rep, u.rep_until), (False, None))

    # ---- daily job
    def test_expire_command_ends_access_and_reminds_once(self):
        expired = self.make_rep("c1", days=-1)
        soon = self.make_rep("c2", days=7)
        later = self.make_rep("c3", days=200)
        out = StringIO()
        call_command("expire_class_reps", stdout=out)
        for u in (expired, soon, later):
            u.refresh_from_db()
        self.assertFalse(expired.is_class_rep)
        self.assertTrue(soon.is_class_rep and soon.rep_reminded)
        self.assertFalse(later.rep_reminded)
        self.assertTrue(Notification.objects.filter(user=expired, title__contains="ended").exists())
        self.assertEqual(Notification.objects.filter(user=soon, title__contains="ends soon").count(), 1)
        self.assertIn("Ended 1", out.getvalue())
        call_command("expire_class_reps", stdout=StringIO())  # running again changes nothing
        self.assertEqual(Notification.objects.filter(user=soon, title__contains="ends soon").count(), 1)
        self.assertEqual(Notification.objects.filter(user=expired).count(), 1)
