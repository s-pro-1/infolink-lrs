from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from apps.academics.models import Campus, Course, Department
from apps.accounts.models import User
from apps.core import analytics
from apps.recommendations.models import RecommendationInteraction as RI
from apps.resources.models import Resource, ResourceDownload
from apps.resources.tests import PW, Fixture


class AnalyticsTests(Fixture):
    def setUp(self):
        self.a = self.make(status=Resource.Status.APPROVED, title="Alpha")
        self.make(title="Waiting")
        other_dept = Department.objects.create(campus=Campus.objects.first(), name="Other")
        other_course = Course.objects.create(department=other_dept, code="Z9", title="Other course")
        self.other_lect = User.objects.create_user("olect", "ol@example.com", PW, role=User.Role.LECTURER, is_verified=True)
        self.b = self.make(user=self.lecturer, status=Resource.Status.APPROVED, title="Elsewhere", course=other_course)
        self.dept_mod = User.objects.create_user("dmod", "dm@example.com", PW, role=User.Role.MODERATOR,
                                                 is_verified=True, moderator_department=self.dept)
        self.admin = User.objects.create_user("adm", "ad@example.com", PW, role=User.Role.ADMIN, is_verified=True)
        for _ in range(3):
            ResourceDownload.objects.create(resource=self.a, user=self.bob)
        ResourceDownload.objects.create(resource=self.b, user=self.bob)
        RI.objects.create(user=self.bob, resource=self.a, kind="impression", source="foryou")
        RI.objects.create(user=self.bob, resource=self.a, kind="click", source="foryou")

    def test_admin_sees_everything(self):
        d = analytics.gather(self.admin)
        self.assertEqual(d["totals"]["approved"], 2)
        self.assertEqual(d["totals"]["pending"], 1)
        self.assertEqual(d["totals"]["downloads"], 4)
        self.assertIn("users", d)

    def test_department_moderator_only_sees_own_department(self):
        d = analytics.gather(self.dept_mod)
        self.assertEqual(d["totals"]["approved"], 1)
        self.assertEqual(d["totals"]["downloads"], 3)
        self.assertEqual([r["label"] for r in d["top_downloaded"]], ["Alpha"])
        self.assertNotIn("users", d)
        self.assertEqual(d["by_department"], [])

    def test_click_rate(self):
        row = analytics.gather(self.admin)["rec_ctr"][0]
        self.assertEqual((row["shown"], row["clicked"], row["rate"]), (1, 1, 100.0))

    def test_old_activity_outside_range_not_counted(self):
        ResourceDownload.objects.update(created_at=timezone.now() - timedelta(days=60))
        self.assertEqual(analytics.gather(self.admin, 30)["totals"]["downloads"], 0)
        self.assertEqual(analytics.gather(self.admin, 90)["totals"]["downloads"], 4)

    def test_weekly_series_is_filled_with_zeros(self):
        weeks = analytics.gather(self.admin, 30)["uploads_weekly"]
        self.assertGreaterEqual(len(weeks), 5)
        self.assertEqual(sum(w["n"] for w in weeks), 3)

    def test_empty_platform_does_not_crash(self):
        Resource.objects.all().delete()
        d = analytics.gather(self.admin)
        self.assertIsNone(d["turnaround_hours"])
        self.assertIsNone(d["oldest_pending"])

    def test_page_access(self):
        url = reverse("core:analytics")
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.login(username="bob", password=PW)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.logout()
        self.client.login(username="dmod", password=PW)
        r = self.client.get(url + "?days=7")
        self.assertContains(r, "Analytics")
        self.assertNotContains(r, "Elsewhere")
        self.client.login(username="adm", password=PW)
        self.assertContains(self.client.get(url + "?days=bogus"), "30 days")

    def test_dashboard_still_requires_login(self):
        self.assertEqual(self.client.get(reverse("core:dashboard")).status_code, 302)
