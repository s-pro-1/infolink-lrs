from django.test import override_settings
from django.urls import reverse

from apps.academics.models import Campus, Course, Department
from apps.accounts import user_admin as ua
from apps.accounts.models import LecturerProfile, StudentProfile, UploadRequest, User
from apps.core.models import AuditLog
from apps.moderation import services as mod
from apps.notifications.models import Notification
from apps.resources.models import Resource
from apps.resources.tests import PW, Fixture


class ManageFixture(Fixture):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.dept2 = Department.objects.create(campus=Campus.objects.first(), name="Nursing")
        cls.nurse_course = Course.objects.create(department=cls.dept2, code="N1", title="Anatomy")
        mk = lambda n, **kw: User.objects.create_user(n, f"{n}@example.com", PW, **kw)
        cls.admin = mk("boss", role=User.Role.ADMIN, is_verified=True, is_staff=True)
        cls.cs_mod = mk("csmod", role=User.Role.MODERATOR, is_verified=True, moderator_department=cls.dept)
        cls.nurse_mod = mk("nursemod", role=User.Role.MODERATOR, is_verified=True, moderator_department=cls.dept2)
        cls.cs_student = mk("csstu", is_verified=True)
        StudentProfile.objects.create(user=cls.cs_student, department=cls.dept)
        cls.nurse_student = mk("nursestu", is_verified=True)
        StudentProfile.objects.create(user=cls.nurse_student, department=cls.dept2)
        cls.cs_lect = mk("cslect", role=User.Role.LECTURER)
        LecturerProfile.objects.create(user=cls.cs_lect, department=cls.dept, staff_note="Staff no 7")

    def post_action(self, actor, target, **data):
        self.client.force_login(actor)
        return self.client.post(reverse("accounts:manage_action", args=[target.pk]), data)


class UploadRuleTests(ManageFixture):
    def test_who_can_upload(self):
        self.assertFalse(self.cs_student.can_upload)                                   # ordinary student
        self.assertTrue(self.alice.can_upload)                                         # verified class rep
        rep_unverified = User.objects.create_user("r", "r@e.com", PW, is_class_rep=True)
        self.assertFalse(rep_unverified.can_upload)
        self.assertFalse(self.cs_lect.can_upload)                                      # lecturer not verified
        lect = User.objects.create_user("l2", "l2@e.com", PW, role=User.Role.LECTURER, is_verified=True)
        self.assertTrue(lect.can_upload)
        self.assertFalse(self.mod.can_upload)

    def test_ordinary_student_is_sent_away_from_upload(self):
        self.client.force_login(self.cs_student)
        for name in ("resources:upload", "resources:share_video"):
            self.assertRedirects(self.client.get(reverse(name)), reverse("core:dashboard"))

    def test_upload_form_only_offers_own_department_courses(self):
        self.client.force_login(self.alice)
        form = self.client.get(reverse("resources:upload")).context["form"]
        codes = set(form.fields["course"].queryset.values_list("code", flat=True))
        self.assertEqual(codes, {"X1", "X2"})
        self.assertNotIn("N1", codes)

    def test_posting_another_departments_course_is_refused(self):
        from apps.resources.tests import pdf, upfile
        self.client.force_login(self.alice)
        resp = self.client.post(reverse("resources:upload"), {
            "file": upfile("n.pdf", pdf()), "title": "Sneaky", "course": self.nurse_course.pk,
            "category": self.cat.pk, "declaration": "on"})
        self.assertEqual(resp.status_code, 200)  # form re-shown with an error
        self.assertFalse(Resource.objects.filter(title="Sneaky").exists())


class RequestAccessTests(ManageFixture):
    def ask(self, user, **kw):
        data = {"student_id": "IUC/001/15", "section": "Year 3 Section 1", "note": "Class rep"}
        data.update(kw)
        return ua.request_upload_access(user, data["student_id"], data["section"], data["note"])

    def test_request_saves_details_and_waits(self):
        req = self.ask(self.cs_student)
        self.assertEqual(req.status, "pending")
        profile = StudentProfile.objects.get(user=self.cs_student)
        self.assertEqual((profile.student_id, profile.section), ("IUC/001/15", "Year 3 Section 1"))
        self.assertTrue(AuditLog.objects.filter(action="account.upload_request").exists())
        with self.assertRaises(ua.ManageError):
            self.ask(self.cs_student)  # second pending request

    def test_request_needs_department_id_and_section(self):
        no_dept = User.objects.create_user("nd", "nd@e.com", PW)
        StudentProfile.objects.create(user=no_dept)
        with self.assertRaises(ua.ManageError):
            self.ask(no_dept)
        with self.assertRaises(ua.ManageError):
            self.ask(self.cs_student, student_id="")
        with self.assertRaises(ua.ManageError):
            self.ask(self.cs_student, section="  ")
        self.assertEqual(UploadRequest.objects.count(), 0)

    def test_lecturers_and_existing_reps_cannot_request(self):
        for who in (self.cs_lect, self.alice):
            with self.assertRaises(ua.ManageError):
                self.ask(who)

    def test_request_page_flow(self):
        self.client.force_login(self.cs_student)
        resp = self.client.post(reverse("accounts:request_access"),
                                {"student_id": "A1", "section": "Y3S1", "note": ""})
        self.assertRedirects(resp, reverse("core:dashboard"))
        self.assertTrue(UploadRequest.objects.filter(user=self.cs_student, status="pending").exists())
        self.assertContains(self.client.get(reverse("core:dashboard")), "waiting for review")

    def test_approval_makes_a_verified_class_rep_and_notifies(self):
        unverified = User.objects.create_user("uv", "uv@e.com", PW)
        StudentProfile.objects.create(user=unverified, department=self.dept)
        req = self.ask(unverified)
        ua.approve_request(req, self.cs_mod)
        unverified.refresh_from_db()
        self.assertTrue(unverified.is_verified and unverified.is_class_rep and unverified.can_upload)
        self.assertTrue(Notification.objects.filter(user=unverified, kind="account", title__contains="approved").exists())
        self.assertTrue(AuditLog.objects.filter(action="account.approve_rep", actor=self.cs_mod).exists())
        with self.assertRaises(ua.ManageError):
            ua.approve_request(req, self.cs_mod)  # already decided

    def test_rejection_needs_reason_and_tells_student(self):
        req = self.ask(self.cs_student)
        with self.assertRaises(ua.ManageError):
            ua.reject_request(req, self.cs_mod, "no")
        ua.reject_request(req, self.cs_mod, "ID does not match the class list")
        self.cs_student.refresh_from_db()
        self.assertFalse(self.cs_student.is_class_rep)
        note = Notification.objects.get(user=self.cs_student, title__contains="not approved")
        self.assertIn("class list", note.message)
        self.ask(self.cs_student)  # may ask again after a rejection


class ScopeTests(ManageFixture):
    def test_department_moderator_sees_only_own_department(self):
        qs = ua.manageable_users(self.cs_mod)
        self.assertIn(self.cs_student, qs)
        self.assertIn(self.cs_lect, qs)
        self.assertNotIn(self.nurse_student, qs)
        self.assertNotIn(self.admin, qs)       # never staff
        self.assertNotIn(self.nurse_mod, qs)

    def test_global_moderator_sees_all_students_and_lecturers_but_no_staff(self):
        qs = ua.manageable_users(self.mod)
        self.assertIn(self.nurse_student, qs)
        self.assertIn(self.cs_student, qs)
        self.assertNotIn(self.cs_mod, qs)

    def test_admin_sees_everyone(self):
        self.assertIn(self.cs_mod, ua.manageable_users(self.admin))

    def test_pages_block_students_and_anonymous(self):
        url = reverse("accounts:manage_list")
        self.assertEqual(self.client.get(url).status_code, 302)
        for who in (self.alice, self.cs_lect, self.cs_student):
            self.client.force_login(who)
            self.assertEqual(self.client.get(url).status_code, 403)

    def test_out_of_scope_detail_and_actions_are_404(self):
        self.client.force_login(self.cs_mod)
        self.assertEqual(self.client.get(reverse("accounts:manage_detail", args=[self.nurse_student.pk])).status_code, 404)
        resp = self.post_action(self.cs_mod, self.nurse_student, action="deactivate")
        self.assertEqual(resp.status_code, 404)

    def test_waiting_tab_lists_lecturers_and_requests(self):
        req = ua.request_upload_access(self.cs_student, "A1", "S1", "")
        self.client.force_login(self.cs_mod)
        resp = self.client.get(reverse("accounts:manage_list"))
        names = [u.username for u in resp.context["page"].object_list]
        self.assertCountEqual(names, ["cslect", "csstu"])
        self.assertContains(resp, "cslect")

    def test_waiting_includes_unverified_students_only_when_approval_required(self):
        fresh = User.objects.create_user("fr", "fr@e.com", PW)
        StudentProfile.objects.create(user=fresh, department=self.dept)
        self.assertNotIn(fresh, ua.waiting_users(self.cs_mod))
        with override_settings(REQUIRE_STUDENT_APPROVAL=True):
            self.assertIn(fresh, ua.waiting_users(self.cs_mod))

    def test_search_by_student_id(self):
        StudentProfile.objects.filter(user=self.cs_student).update(student_id="IUC/777/15")
        self.client.force_login(self.cs_mod)
        resp = self.client.get(reverse("accounts:manage_list"), {"show": "students", "q": "777"})
        self.assertEqual([u.username for u in resp.context["page"].object_list], ["csstu"])

    def test_moderator_verifies_lecturer_in_scope(self):
        self.post_action(self.cs_mod, self.cs_lect, action="verify")
        self.cs_lect.refresh_from_db()
        self.assertTrue(self.cs_lect.is_verified)
        self.assertTrue(Notification.objects.filter(user=self.cs_lect, kind="account").exists())

    def test_revoke_class_rep(self):
        ua.revoke_class_rep(self.alice, self.mod)
        self.alice.refresh_from_db()
        self.assertFalse(self.alice.can_upload)


class AdminOnlyTests(ManageFixture):
    def test_moderator_cannot_change_roles_or_deactivate(self):
        self.post_action(self.cs_mod, self.cs_student, action="set_role", role="moderator", department="all")
        self.post_action(self.cs_mod, self.cs_student, action="deactivate")
        self.cs_student.refresh_from_db()
        self.assertEqual(self.cs_student.role, "student")
        self.assertTrue(self.cs_student.is_active)

    def test_admin_makes_department_moderator(self):
        self.post_action(self.admin, self.cs_lect, action="set_role", role="moderator", department=str(self.dept2.pk))
        self.cs_lect.refresh_from_db()
        self.assertEqual((self.cs_lect.role, self.cs_lect.moderator_department_id), ("moderator", self.dept2.pk))
        self.assertTrue(self.cs_lect.is_verified)

    def test_moderator_role_needs_a_department_choice(self):
        self.post_action(self.admin, self.cs_lect, action="set_role", role="moderator", department="")
        self.cs_lect.refresh_from_db()
        self.assertEqual(self.cs_lect.role, "lecturer")

    def test_cannot_create_admins_or_touch_self_or_superusers(self):
        with self.assertRaises(ua.ManageError):
            ua.set_role(self.cs_student, self.admin, "admin")
        with self.assertRaises(ua.ManageError):
            ua.set_role(self.admin, self.admin, "student")
        with self.assertRaises(ua.ManageError):
            ua.set_active(self.admin, self.admin, False)

    def test_deactivated_user_cannot_log_in(self):
        ua.set_active(self.cs_student, self.admin, False)
        self.assertFalse(self.client.login(username="csstu", password=PW))
        ua.set_active(self.cs_student, self.admin, True)
        self.assertTrue(self.client.login(username="csstu", password=PW))


class StudentApprovalSettingTests(ManageFixture):
    def test_open_by_default(self):
        fresh = User.objects.create_user("open", "open@e.com", PW)
        StudentProfile.objects.create(user=fresh, department=self.dept)
        self.client.force_login(fresh)
        self.assertEqual(self.client.get(reverse("resources:browse")).status_code, 200)

    @override_settings(REQUIRE_STUDENT_APPROVAL=True)
    def test_unapproved_student_is_kept_to_profile_and_dashboard(self):
        fresh = User.objects.create_user("wait", "wait@e.com", PW)
        StudentProfile.objects.create(user=fresh, department=self.dept)
        self.client.force_login(fresh)
        self.assertRedirects(self.client.get(reverse("resources:browse")), reverse("core:dashboard"))
        self.assertRedirects(self.client.get(reverse("recommendations:for_you")), reverse("core:dashboard"))
        self.assertEqual(self.client.get(reverse("accounts:profile")).status_code, 200)
        self.assertContains(self.client.get(reverse("core:dashboard")), "waiting for approval")
        self.client.force_login(self.cs_student)  # verified student
        self.assertEqual(self.client.get(reverse("resources:browse")).status_code, 200)


class DepartmentModerationTests(ManageFixture):
    def setUp(self):
        super().setUp()
        self.cs_item = self.make(title="CS item")
        self.nurse_item = self.make(title="Nurse item", course=self.nurse_course)

    def test_queue_shows_only_own_department(self):
        self.client.force_login(self.cs_mod)
        titles = [r.title for r in self.client.get(reverse("moderation:queue")).context["items"]]
        self.assertEqual(titles, ["CS item"])
        self.client.force_login(self.mod)  # global moderator
        titles = [r.title for r in self.client.get(reverse("moderation:queue")).context["items"]]
        self.assertCountEqual(titles, ["CS item", "Nurse item"])

    def test_cannot_open_or_act_on_other_department(self):
        self.client.force_login(self.cs_mod)
        self.assertEqual(self.client.get(reverse("moderation:review", args=[self.nurse_item.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("moderation:approve", args=[self.nurse_item.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("moderation:reject", args=[self.nurse_item.pk]),
                                          {"reason": "not good enough"}).status_code, 404)
        self.nurse_item.refresh_from_db()
        self.assertEqual(self.nurse_item.status, Resource.Status.PENDING)

    def test_can_act_on_own_department(self):
        self.client.force_login(self.cs_mod)
        resp = self.client.post(reverse("moderation:approve", args=[self.cs_item.pk]))
        self.assertEqual(resp.status_code, 302)
        self.cs_item.refresh_from_db()
        self.assertEqual(self.cs_item.status, Resource.Status.APPROVED)

    def test_pending_item_hidden_from_other_departments_moderator(self):
        self.assertTrue(self.nurse_item.can_be_seen_by(self.nurse_mod))
        self.assertFalse(self.nurse_item.can_be_seen_by(self.cs_mod))
        self.client.force_login(self.cs_mod)
        self.assertEqual(self.client.get(reverse("resources:detail", args=[self.nurse_item.pk])).status_code, 404)

    def test_dashboard_pending_count_is_scoped(self):
        self.client.force_login(self.cs_mod)
        self.assertEqual(self.client.get(reverse("core:dashboard")).context["pending_count"], 1)

    def test_review_hide_is_scoped(self):
        from apps.interactions import services as inter
        mod.approve(self.nurse_item, self.nurse_mod)
        inter.rate_resource(self.nurse_student, self.nurse_item, 3, "meh")
        from apps.interactions.models import Review
        review = Review.objects.get()
        self.client.force_login(self.cs_mod)
        self.assertEqual(self.client.post(reverse("interactions:hide_review", args=[review.pk])).status_code, 404)
        self.client.force_login(self.nurse_mod)
        self.client.post(reverse("interactions:hide_review", args=[review.pk]))
        review.refresh_from_db()
        self.assertTrue(review.is_hidden)
