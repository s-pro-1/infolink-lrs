from django.test import override_settings
from django.urls import reverse

from apps.academics.models import Campus, Course, Department
from apps.accounts.models import StudentProfile, User
from apps.core.models import AuditLog
from apps.moderation import reports
from apps.moderation.models import ResourceReport as R
from apps.notifications.models import Notification
from apps.resources.models import Resource
from apps.resources.tests import PW, Fixture


class ReportFixture(Fixture):
    def setUp(self):
        self.res = self.make(status=Resource.Status.APPROVED)  # uploaded by alice
        self.reader = self.bob

    def login(self, user):
        self.client.login(username=user.username, password=PW)

    def file(self, user=None, reason="wrong_content", details="Page 3 is wrong"):
        return reports.create_report(user or self.bob, self.res, reason, details)


class ReportCreationTests(ReportFixture):
    def test_reader_can_report_and_it_is_audited(self):
        self.login(self.bob)
        r = self.client.post(reverse("moderation:report_resource", args=[self.res.pk]),
                             {"reason": "wrong_content", "details": "Page 3 is wrong"})
        self.assertRedirects(r, reverse("resources:detail", args=[self.res.pk]))
        rep = R.objects.get()
        self.assertEqual((rep.reporter, rep.status), (self.bob, R.Status.OPEN))
        self.assertTrue(AuditLog.objects.filter(action="report.create").exists())

    def test_anonymous_user_is_sent_to_login(self):
        r = self.client.get(reverse("moderation:report_resource", args=[self.res.pk]))
        self.assertEqual(r.status_code, 302)
        self.assertIn("login", r.url)

    def test_cannot_report_own_upload(self):
        self.login(self.alice)
        self.client.post(reverse("moderation:report_resource", args=[self.res.pk]), {"reason": "broken"})
        self.assertEqual(R.objects.count(), 0)

    def test_cannot_report_same_item_twice_while_open(self):
        self.file()
        with self.assertRaises(reports.ReportError):
            self.file()

    def test_pending_material_cannot_be_reported_and_looks_missing_to_others(self):
        pending = self.make(title="Draft")
        self.login(self.bob)
        r = self.client.get(reverse("moderation:report_resource", args=[pending.pk]))
        self.assertEqual(r.status_code, 404)

    def test_unverified_student_blocked_when_approval_required(self):
        with override_settings(REQUIRE_STUDENT_APPROVAL=True):
            self.assertTrue(reports.block_reason(self.unverified, self.res))

    def test_other_reason_needs_details_and_bad_reason_rejected(self):
        with self.assertRaises(reports.ReportError):
            reports.create_report(self.bob, self.res, "other", "")
        with self.assertRaises(reports.ReportError):
            reports.create_report(self.bob, self.res, "nonsense", "x")

    def test_daily_limit(self):
        with override_settings(REPORTS_PER_DAY=2):
            for i in range(2):
                other = self.make(status=Resource.Status.APPROVED, title=f"R{i}")
                reports.create_report(self.bob, other, "broken", "")
            third = self.make(status=Resource.Status.APPROVED, title="R3")
            with self.assertRaises(reports.ReportError):
                reports.create_report(self.bob, third, "broken", "")

    def test_report_link_shown_to_reader_not_to_uploader(self):
        url = reverse("moderation:report_resource", args=[self.res.pk])
        self.login(self.bob)
        self.assertContains(self.client.get(reverse("resources:detail", args=[self.res.pk])), url)
        self.client.logout()
        self.login(self.alice)
        self.assertNotContains(self.client.get(reverse("resources:detail", args=[self.res.pk])), url)


class ReportHandlingTests(ReportFixture):
    def test_students_cannot_open_report_pages(self):
        rep = self.file()
        self.login(self.bob)
        self.assertEqual(self.client.get(reverse("moderation:reports")).status_code, 403)
        self.assertEqual(self.client.get(reverse("moderation:report_detail", args=[rep.pk])).status_code, 403)

    def test_moderator_sees_open_reports(self):
        rep = self.file()
        self.login(self.mod)
        r = self.client.get(reverse("moderation:reports"))
        self.assertContains(r, "Sample notes")
        self.assertEqual(self.client.get(reverse("moderation:report_detail", args=[rep.pk])).status_code, 200)

    def test_dismiss_notifies_reporter_and_keeps_material(self):
        rep = self.file()
        reports.handle_report(rep, self.mod, "dismiss")
        rep.refresh_from_db(); self.res.refresh_from_db()
        self.assertEqual(rep.status, R.Status.DISMISSED)
        self.assertEqual(self.res.status, Resource.Status.APPROVED)
        self.assertTrue(Notification.objects.filter(user=self.bob, kind="report").exists())

    def test_hide_hides_material_closes_other_reports_and_tells_everyone(self):
        first = self.file(self.bob)
        second = self.file(self.lecturer, reason="offensive", details="")
        reports.handle_report(first, self.mod, "hide", "Removed: wrong content")
        self.res.refresh_from_db(); second.refresh_from_db()
        self.assertEqual(self.res.status, Resource.Status.HIDDEN)
        self.assertEqual(second.status, R.Status.RESOLVED)
        self.assertTrue(Notification.objects.filter(user=self.alice, kind="report").exists())
        self.assertTrue(Notification.objects.filter(user=self.lecturer, kind="report").exists())
        self.assertTrue(AuditLog.objects.filter(action="report.hide").exists())

    def test_resolve_and_hide_need_a_note(self):
        rep = self.file()
        for action in ("resolve", "hide"):
            with self.assertRaises(reports.ReportError):
                reports.handle_report(rep, self.mod, action, "")

    def test_cannot_handle_twice(self):
        rep = self.file()
        reports.handle_report(rep, self.mod, "dismiss")
        with self.assertRaises(reports.ReportError):
            reports.handle_report(rep, self.mod, "dismiss")

    def test_post_through_the_page(self):
        rep = self.file()
        self.login(self.mod)
        r = self.client.post(reverse("moderation:report_detail", args=[rep.pk]), {"action": "resolve", "note": "Fixed with uploader"})
        self.assertRedirects(r, reverse("moderation:reports"))
        rep.refresh_from_db()
        self.assertEqual(rep.outcome, "Fixed with uploader")

    def test_department_moderator_cannot_see_or_handle_other_department_reports(self):
        other_dept = Department.objects.create(campus=Campus.objects.first(), name="Other")
        outsider = User.objects.create_user("outsider", "o@example.com", PW, role=User.Role.MODERATOR,
                                            is_verified=True, moderator_department=other_dept)
        rep = self.file()
        self.login(outsider)
        self.assertEqual(self.client.get(reverse("moderation:report_detail", args=[rep.pk])).status_code, 404)
        self.assertNotContains(self.client.get(reverse("moderation:reports")), "Sample notes")
        with self.assertRaises(reports.ReportError):
            reports.handle_report(rep, outsider, "dismiss")
