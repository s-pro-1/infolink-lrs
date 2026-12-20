from django.urls import reverse

from apps.academics.services import set_student_courses
from apps.accounts.models import User
from apps.moderation import services as mod
from apps.resources.models import Resource
from apps.resources.services import quarantine_infected
from apps.resources.tests import PW, Fixture

from . import services
from .models import Announcement, Notification


class NotificationTests(Fixture):
    def test_approval_notifies_uploader_and_enrolled_students_only(self):
        set_student_courses(self.alice, [self.course])   # the uploader is enrolled too
        set_student_courses(self.bob, [self.course])
        other = User.objects.create_user("carl", "carl@example.com", PW, is_verified=True)
        set_student_courses(other, [self.course2])        # different course
        r = self.make(title="Fresh notes")
        mod.approve(r, self.mod)
        self.assertEqual(Notification.objects.filter(user=self.alice, kind="approved").count(), 1)
        self.assertEqual(Notification.objects.filter(user=self.alice, kind="new_relevant").count(), 0)
        self.assertEqual(Notification.objects.filter(user=self.bob, kind="new_relevant").count(), 1)
        self.assertEqual(Notification.objects.filter(user=other).count(), 0)
        self.assertEqual(Notification.objects.filter(user=self.mod).count(), 0)

    def test_rejection_includes_reason(self):
        r = self.make()
        mod.reject(r, self.mod, "Wrong course selected")
        n = Notification.objects.get(user=self.alice, kind="rejected")
        self.assertIn("Wrong course selected", n.message)

    def test_quarantine_notifies_uploader(self):
        r = self.make()
        quarantine_infected(r, "Eicar")
        n = Notification.objects.get(user=self.alice, kind="rejected")
        self.assertIn("security scan", n.message)
        self.assertNotIn("Eicar", n.message + n.title)  # scanner detail is not leaked

    def test_inbox_is_private(self):
        services.notify(self.alice, "announcement", "Alice only")
        services.notify(self.bob, "announcement", "Bob only")
        self.client.force_login(self.bob)
        html = self.client.get(reverse("notifications:inbox")).content.decode()
        self.assertIn("Bob only", html)
        self.assertNotIn("Alice only", html)

    def test_cannot_open_someone_elses_notification(self):
        n = services.notify(self.alice, "approved", "Private", url="/dashboard/")
        self.client.force_login(self.bob)
        self.assertEqual(self.client.get(reverse("notifications:open", args=[n.pk])).status_code, 404)
        n.refresh_from_db()
        self.assertFalse(n.is_read)

    def test_open_marks_read_and_only_redirects_inside_the_site(self):
        self.client.force_login(self.bob)
        good = services.notify(self.bob, "approved", "Good", url="/dashboard/")
        resp = self.client.get(reverse("notifications:open", args=[good.pk]))
        self.assertRedirects(resp, "/dashboard/")
        good.refresh_from_db()
        self.assertTrue(good.is_read)
        for bad_url in ("https://evil.example/", "//evil.example/x", "javascript:alert(1)", "/\\evil.example"):
            n = services.notify(self.bob, "approved", "Bad", url=bad_url)
            resp = self.client.get(reverse("notifications:open", args=[n.pk]))
            self.assertEqual(resp["Location"], reverse("notifications:inbox"), bad_url)

    def test_mark_all_read_and_unread_count(self):
        services.notify(self.bob, "approved", "One")
        services.notify(self.bob, "approved", "Two")
        services.notify(self.alice, "approved", "Not bobs")
        self.client.force_login(self.bob)
        resp = self.client.get(reverse("notifications:inbox"))
        self.assertEqual(int(str(resp.context["unread_notifications"])), 2)
        self.assertEqual(self.client.get(reverse("notifications:mark_all_read")).status_code, 405)
        self.client.post(reverse("notifications:mark_all_read"))
        self.assertEqual(Notification.objects.filter(user=self.bob, is_read=False).count(), 0)
        self.assertEqual(Notification.objects.filter(user=self.alice, is_read=False).count(), 1)

    def test_announcement_audiences(self):
        def send(audience):
            a = Announcement.objects.create(title=f"To {audience}", message="Hello", audience=audience)
            return services.send_announcement(a), a
        n_all, _ = send("all")
        self.assertTrue(Notification.objects.filter(user=self.mod, title="To all").exists())
        n_students, _ = send("students")
        self.assertTrue(Notification.objects.filter(user=self.bob, title="To students").exists())
        self.assertFalse(Notification.objects.filter(user=self.lecturer, title="To students").exists())
        send("lecturers")
        self.assertTrue(Notification.objects.filter(user=self.lecturer, title="To lecturers").exists())
        self.assertFalse(Notification.objects.filter(user=self.bob, title="To lecturers").exists())
        self.assertGreater(n_all, n_students)

    def test_inactive_users_are_skipped(self):
        User.objects.filter(pk=self.bob.pk).update(is_active=False)
        a = Announcement.objects.create(title="X", message="m")
        services.send_announcement(a)
        self.assertFalse(Notification.objects.filter(user=self.bob).exists())

    def test_login_required(self):
        self.assertEqual(self.client.get(reverse("notifications:inbox")).status_code, 302)
