from datetime import timedelta
from io import StringIO

from django.core.management import call_command
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from apps.academics.models import AcademicProgram, Course, Department
from apps.academics.services import set_student_courses
from apps.accounts.models import StudentProfile, User
from apps.interactions.models import Bookmark
from apps.interactions import services as inter
from apps.resources.models import Resource, ResourceDownload
from apps.resources.services import create_video
from apps.resources.tests import PW, Fixture

from . import engine, tracking
from .models import RecommendationInteraction as RI


class RecFixture(Fixture):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        from apps.academics.models import Campus
        cls.dept2 = Department.objects.create(campus=Campus.objects.first(), name="Other dept")
        cls.far = Course.objects.create(department=cls.dept2, code="Z9", title="Faraway", level=2)
        cls.program = AcademicProgram.objects.create(department=cls.dept, name="BSc Something")

    def approved(self, **kw):
        return self.make(status=Resource.Status.APPROVED, **kw)

    def titles(self, user, **kw):
        return [r.title for r in engine.recommended_for_you(user, **kw)]

    def video(self, title="A video", vid="dQw4w9WgXcQ", **kw):
        v = create_video(user=kw.pop("user", self.alice), video_id=vid, title=title, description="",
                         course=kw.pop("course", self.course), category=self.cat, tags=kw.pop("tags", ""))
        v.status = Resource.Status.APPROVED
        v.save()
        return v


class RankingTests(RecFixture):
    def test_course_beats_department_beats_general(self):
        set_student_courses(self.bob, [self.course])
        self.approved(title="General", course=self.far)
        self.approved(title="Department", course=self.course2)
        self.approved(title="Mine", course=self.course)
        self.assertEqual(self.titles(self.bob), ["Mine", "Department", "General"])

    def test_reason_text_names_the_signal(self):
        set_student_courses(self.bob, [self.course])
        self.approved(title="Mine", course=self.course)
        top = engine.recommended_for_you(self.bob)[0]
        self.assertTrue(top.reason.startswith("Recommended because it matches your course Databases"), top.reason)

    def test_weights_are_configurable(self):
        StudentProfile.objects.filter(user=self.bob).update(current_level=2)
        bob = User.objects.get(pk=self.bob.pk)
        set_student_courses(bob, [self.course])
        self.approved(title="Enrolled", course=self.course)
        self.approved(title="LevelMatch", course=self.far)  # level 2, other department
        self.assertEqual(self.titles(bob)[0], "Enrolled")
        with override_settings(RECOMMENDATION_WEIGHTS={"course": 0, "department": 0, "level": 50}):
            self.assertEqual(self.titles(bob)[0], "LevelMatch")

    def test_program_signal(self):
        self.course2.programs.add(self.program)
        StudentProfile.objects.filter(user=self.bob).update(program=self.program, department=None)
        bob = User.objects.get(pk=self.bob.pk)
        self.approved(title="General", course=self.far)
        self.approved(title="ProgramCourse", course=self.course2)
        recs = engine.recommended_for_you(bob)
        self.assertEqual(recs[0].title, "ProgramCourse")
        self.assertIn("your program", recs[0].reason)

    def test_interest_signal(self):
        StudentProfile.objects.filter(user=self.bob).update(department=None, interests="python, art")
        bob = User.objects.get(pk=self.bob.pk)
        self.approved(title="Cooking", course=self.far)
        self.approved(title="Intro to Python", course=self.far)
        recs = engine.recommended_for_you(bob)
        self.assertEqual(recs[0].title, "Intro to Python")
        self.assertIn("your interest in python", recs[0].reason)

    def test_short_interest_words_are_ignored(self):
        StudentProfile.objects.filter(user=self.bob).update(department=None, interests="it, ai")
        bob = User.objects.get(pk=self.bob.pk)
        self.approved(title="Bait", course=self.far)
        self.assertFalse(engine.build_context(bob).interests)

    def test_behaviour_signal_from_saved_tags(self):
        StudentProfile.objects.filter(user=self.bob).update(department=None)
        bob = User.objects.get(pk=self.bob.pk)
        liked = self.approved(title="Liked algebra", course=self.far, tags="algebra")
        self.approved(title="Neighbour", course=self.far, tags="algebra")
        self.approved(title="Unrelated", course=self.far, tags="cooking")
        Bookmark.objects.create(user=bob, resource=liked)
        recs = engine.recommended_for_you(bob)
        self.assertEqual(recs[0].title, "Neighbour")
        self.assertIn("similar to material you saved", recs[0].reason)

    def test_deterministic(self):
        set_student_courses(self.bob, [self.course])
        for i in range(5):
            self.approved(title=f"R{i}", course=self.course)
        first = [r.pk for r in engine.recommended_for_you(self.bob)]
        self.assertEqual(first, [r.pk for r in engine.recommended_for_you(self.bob)])

    def test_rating_quality_lifts_ranking_between_equals(self):
        a, b = self.approved(title="Plain", course=self.far), self.approved(title="Loved", course=self.far)
        for i in range(4):
            inter.rate_resource(User.objects.create_user(f"q{i}", f"q{i}@e.com", PW, is_verified=True), b, 5)
        Resource.objects.filter(pk=a.pk).update(created_at=b.created_at)
        recs = engine.recommended_for_you(self.bob)
        self.assertEqual(recs[0].title, "Loved")


class ExclusionTests(RecFixture):
    def test_never_recommends_unapproved_or_own(self):
        set_student_courses(self.bob, [self.course])
        for status in (Resource.Status.PENDING, Resource.Status.REJECTED, Resource.Status.HIDDEN):
            self.make(title=f"is {status}", status=status, course=self.course)
        self.approved(title="Visible", course=self.course)
        self.make(user=self.bob, title="Bobs own", status=Resource.Status.APPROVED, course=self.course)
        self.assertEqual(self.titles(self.bob), ["Visible"])

    def test_saved_rated_downloaded_are_not_repeated(self):
        set_student_courses(self.bob, [self.course])
        saved, rated, dl, fresh = (self.approved(title=t, course=self.course) for t in ("Saved", "Rated", "Downloaded", "Fresh"))
        Bookmark.objects.create(user=self.bob, resource=saved)
        inter.rate_resource(self.bob, rated, 4)
        ResourceDownload.objects.create(user=self.bob, resource=dl)
        self.assertEqual(self.titles(self.bob), ["Fresh"])

    def test_viewed_videos_are_not_repeated_but_viewed_documents_are(self):
        set_student_courses(self.bob, [self.course])
        v = self.video("Watched")
        d = self.approved(title="Read doc", course=self.course)
        RI.objects.create(user=self.bob, resource=v, kind=RI.Kind.VIEW)
        RI.objects.create(user=self.bob, resource=d, kind=RI.Kind.VIEW)
        titles = self.titles(self.bob)
        self.assertNotIn("Watched", titles)
        self.assertIn("Read doc", titles)

    def test_videos_list_only_videos(self):
        self.video("Only video")
        self.approved(title="A document")
        self.assertEqual([r.title for r in engine.recommended_videos(self.bob)], ["Only video"])


class ColdStartTests(RecFixture):
    def test_new_user_gets_general_items(self):
        newbie = User.objects.create_user("fresh", "fresh@example.com", PW, is_verified=True)
        StudentProfile.objects.create(user=newbie)
        self.approved(title="Anything", course=self.far)
        self.assertFalse(engine.has_personal_signals(newbie))
        self.assertEqual(self.titles(newbie), ["Anything"])
        self.client.force_login(newbie)
        resp = self.client.get(reverse("core:dashboard"))
        self.assertTrue(resp.context["cold_start"])
        self.assertContains(resp, "We do not know much about you yet")

    def test_empty_platform_does_not_crash(self):
        self.client.force_login(self.bob)
        self.assertEqual(self.client.get(reverse("core:dashboard")).status_code, 200)

    def test_lecturer_home_shows_recently_added(self):
        self.approved(title="Anything")
        self.client.force_login(self.lecturer)
        page = self.client.get(reverse("core:dashboard"))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "Recently added")
        self.assertContains(page, "Anything")

    def test_old_for_you_link_goes_to_home(self):
        self.client.force_login(self.bob)
        self.assertRedirects(self.client.get(reverse("recommendations:for_you")), reverse("core:dashboard"))

    def test_login_required(self):
        self.assertEqual(self.client.get(reverse("recommendations:for_you")).status_code, 302)


class RelatedTests(RecFixture):
    def test_same_course_first_then_shared_tags_and_no_unapproved(self):
        base = self.approved(title="Base", course=self.course, tags="sql")
        same = self.approved(title="Same course", course=self.course)
        tagged = self.approved(title="Tag cousin", course=self.far, tags="sql")
        self.approved(title="Unrelated", course=self.far, tags="cooking")
        self.make(title="Pending cousin", course=self.course, tags="sql")  # pending
        titles = [r.title for r in engine.related_resources(base, 4)]
        self.assertEqual(titles, ["Same course", "Tag cousin"])
        self.assertNotIn("Base", titles)

    def test_related_respects_kind(self):
        base = self.approved(title="Doc", course=self.course)
        self.video("Vid", course=self.course)
        self.assertEqual(engine.related_resources(base, 4), [])


class TrackingTests(RecFixture):
    def test_click_source_allowlist_and_dedupe(self):
        r = self.approved()
        self.assertFalse(tracking.record_click(self.bob, r, "evil"))
        self.assertTrue(tracking.record_click(self.bob, r, "foryou"))
        self.assertFalse(tracking.record_click(self.bob, r, "foryou"))  # same day
        self.assertEqual(RI.objects.filter(kind="click").count(), 1)

    def test_impressions_dedupe(self):
        rs = [self.approved(title=f"R{i}") for i in range(3)]
        self.assertEqual(tracking.record_impressions(self.bob, rs, "foryou"), 3)
        self.assertEqual(tracking.record_impressions(self.bob, rs, "foryou"), 0)
        self.assertEqual(tracking.record_impressions(self.bob, rs, "popular"), 3)  # different block
        self.assertEqual(tracking.record_impressions(self.bob, rs, "nonsense"), 0)

    def test_view_not_recorded_for_own_or_unapproved(self):
        r = self.approved()
        self.assertFalse(tracking.record_view(self.alice, r))
        self.assertTrue(tracking.record_view(self.bob, r))
        self.assertFalse(tracking.record_view(self.bob, r))
        pending = self.make()
        self.assertFalse(tracking.record_view(self.mod, pending))

    def test_detail_page_records_click_only_for_known_source(self):
        r = self.approved()
        self.client.force_login(self.bob)
        self.client.get(reverse("resources:detail", args=[r.pk]), {"src": "bogus"})
        self.assertEqual(RI.objects.filter(kind="click").count(), 0)
        self.client.get(reverse("resources:detail", args=[r.pk]), {"src": "foryou"})
        self.assertEqual(RI.objects.filter(kind="click", source="foryou").count(), 1)
        self.assertEqual(RI.objects.filter(kind="view").count(), 1)

    def test_purge_command_removes_only_old_rows(self):
        r = self.approved()
        old = RI.objects.create(user=self.bob, resource=r, kind="impression", source="foryou")
        new = RI.objects.create(user=self.bob, resource=r, kind="click", source="foryou")
        RI.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=400))
        out = StringIO()
        call_command("purge_interactions", stdout=out)
        self.assertIn("Deleted 1", out.getvalue())
        self.assertEqual(list(RI.objects.values_list("pk", flat=True)), [new.pk])


class PageTests(RecFixture):
    def test_home_shows_picks_with_reasons_and_logs_impressions(self):
        set_student_courses(self.bob, [self.course])
        self.approved(title="Dash pick", course=self.course)
        self.video("Dash video", course=self.course)
        self.client.force_login(self.bob)
        resp = self.client.get(reverse("core:dashboard"))
        self.assertContains(resp, "Picked for you")
        self.assertContains(resp, "Dash pick")
        self.assertContains(resp, "Videos you may like")
        self.assertContains(resp, "?src=foryou")
        self.assertContains(resp, 'class="lr-reason"')
        self.assertGreaterEqual(RI.objects.filter(kind="impression", user=self.bob).count(), 2)

    def test_picks_come_before_checklist_and_checklist_hides_when_complete(self):
        set_student_courses(self.bob, [self.course])
        self.approved(title="Dash pick", course=self.course)
        self.client.force_login(self.bob)
        html = self.client.get(reverse("core:dashboard")).content.decode()
        if "Set up your profile" in html:
            self.assertLess(html.index("Picked for you"), html.index("Set up your profile"))
        profile = self.bob.student_profile
        profile.department, profile.program, profile.interests = self.dept, self.program, "algorithms"
        profile.save()
        html = self.client.get(reverse("core:dashboard")).content.decode()
        self.assertNotIn("Set up your profile", html)

    def test_new_in_your_courses_does_not_repeat_picks(self):
        set_student_courses(self.bob, [self.course])
        self.approved(title="Only one", course=self.course)
        self.client.force_login(self.bob)
        resp = self.client.get(reverse("core:dashboard"))
        self.assertEqual(resp.content.decode().count(">Only one<"), 1)

    @override_settings(REQUIRE_STUDENT_APPROVAL=True)
    def test_student_waiting_for_approval_sees_no_materials(self):
        fresh = User.objects.create_user("waiting", "waiting@example.com", PW)
        StudentProfile.objects.create(user=fresh, department=self.dept)
        self.approved(title="Hidden until approved")
        self.client.force_login(fresh)
        page = self.client.get(reverse("core:dashboard"))
        self.assertContains(page, "waiting for approval")
        self.assertNotContains(page, "Hidden until approved")

    def test_menu_has_plain_text_links_and_no_for_you(self):
        self.client.force_login(self.bob)
        html = self.client.get(reverse("core:dashboard")).content.decode()
        for needle in (">Dashboard<", ">Browse<", ">Videos<", "/notifications/", "/library/"):
            self.assertIn(needle, html, needle)
        self.assertNotIn("/for-you/", html)
        self.assertNotIn(">For you<", html)
        self.assertNotIn("lr-manage", html)
        self.assertNotIn(">Users", html)

    def test_staff_links_only_for_moderators(self):
        self.client.force_login(self.mod)
        html = self.client.get(reverse("core:dashboard")).content.decode()
        for needle in (">Users", ">Review", "/moderation/reports/", "/analytics/"):
            self.assertIn(needle, html, needle)
        self.client.force_login(self.lecturer)
        html = self.client.get(reverse("core:dashboard")).content.decode()
        self.assertNotIn("/moderation/reports/", html)
        self.assertNotIn("/analytics/", html)
