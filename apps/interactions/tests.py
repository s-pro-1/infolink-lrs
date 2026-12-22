from django.test import override_settings
from django.urls import reverse

from apps.accounts.models import User
from apps.core.models import AuditLog
from apps.resources.models import Resource
from apps.resources.tests import PW, Fixture

from . import services
from .models import Bookmark, Rating, Review
from .services import InteractionError, bayesian_score


def fresh(resource):
    return Resource.objects.get(pk=resource.pk)


class InteractionFixture(Fixture):
    def voter(self, name):
        return User.objects.create_user(name, f"{name}@example.com", PW, is_verified=True)

    def approved(self, **kw):
        return self.make(status=Resource.Status.APPROVED, **kw)


class BookmarkTests(InteractionFixture):
    def test_toggle_saves_and_unsaves(self):
        r = self.approved()
        self.client.force_login(self.bob)
        url = reverse("interactions:toggle_bookmark", args=[r.pk])
        self.client.post(url)
        self.assertTrue(Bookmark.objects.filter(user=self.bob, resource=r).exists())
        self.client.post(url)
        self.assertFalse(Bookmark.objects.filter(user=self.bob, resource=r).exists())

    def test_next_redirect_is_limited_to_this_site(self):
        r = self.approved()
        self.client.force_login(self.bob)
        url = reverse("interactions:toggle_bookmark", args=[r.pk])
        self.assertRedirects(self.client.post(url, {"next": "/dashboard/"}), "/dashboard/")
        for bad in ("https://evil.example/", "//evil.example/", "javascript:alert(1)"):
            resp = self.client.post(url, {"next": bad})
            self.assertEqual(resp.status_code, 302)
            self.assertEqual(resp["Location"], reverse("resources:detail", args=[r.pk]), bad)

    def test_pending_resource_cannot_be_saved(self):
        r = self.make()  # pending, uploaded by alice
        self.client.force_login(self.bob)
        self.assertEqual(self.client.post(reverse("interactions:toggle_bookmark", args=[r.pk])).status_code, 404)
        self.client.force_login(self.alice)  # even the uploader cannot bookmark it yet
        self.client.post(reverse("interactions:toggle_bookmark", args=[r.pk]))
        self.assertFalse(Bookmark.objects.exists())

    def test_get_is_not_allowed_and_login_is_required(self):
        r = self.approved()
        url = reverse("interactions:toggle_bookmark", args=[r.pk])
        self.assertEqual(self.client.post(url).status_code, 302)  # anonymous -> login
        self.assertFalse(Bookmark.objects.exists())
        self.client.force_login(self.bob)
        self.assertEqual(self.client.get(url).status_code, 405)

    def test_saved_page_is_private_and_hides_unapproved(self):
        mine, theirs, gone = self.approved(title="Mine saved"), self.approved(title="Theirs saved"), self.approved(title="Gone later")
        Bookmark.objects.create(user=self.bob, resource=mine)
        Bookmark.objects.create(user=self.bob, resource=gone)
        Bookmark.objects.create(user=self.alice, resource=theirs)
        gone.status = Resource.Status.HIDDEN
        gone.save()
        self.client.force_login(self.bob)
        html = self.client.get(reverse("interactions:saved")).content.decode()
        self.assertIn("Mine saved", html)
        self.assertNotIn("Theirs saved", html)
        self.assertNotIn("Gone later", html)

    def test_save_button_state_shown_on_cards(self):
        r = self.approved(title="Cardy")
        Bookmark.objects.create(user=self.bob, resource=r)
        self.client.force_login(self.bob)
        html = self.client.get(reverse("resources:browse")).content.decode()
        self.assertIn("&#10003; Saved", html)


class RatingTests(InteractionFixture):
    def rate(self, user, r, value, text=""):
        self.client.force_login(user)
        return self.client.post(reverse("interactions:rate", args=[r.pk]), {"value": value, "text": text})

    def test_bayesian_formula(self):
        self.assertEqual(bayesian_score(0, 0), 0)
        self.assertAlmostEqual(bayesian_score(4.0, 2), 3.4)

    def test_eligibility(self):
        r = self.approved()
        self.assertEqual(services.rating_block_reason(self.bob, r), "")
        self.assertTrue(services.rating_block_reason(self.alice, r))       # own upload
        self.assertEqual(services.rating_block_reason(self.unverified, r), "")  # open registration: students may rate
        with override_settings(REQUIRE_STUDENT_APPROVAL=True):
            self.assertTrue(services.rating_block_reason(self.unverified, r))  # unapproved while approval is required
        self.assertTrue(services.rating_block_reason(self.mod, r))         # moderators review, not rate
        pending = self.make()
        self.assertTrue(services.rating_block_reason(self.bob, pending))   # not approved
        for who in (self.alice, self.mod):
            with self.assertRaises(InteractionError):
                services.rate_resource(who, r, 5)
        self.assertEqual(Rating.objects.count(), 0)

    def test_one_rating_per_user_and_aggregates(self):
        r = self.approved()
        self.rate(self.bob, r, 5)
        self.rate(self.lecturer, r, 3)
        self.rate(self.bob, r, 5)  # same user again: updates, never duplicates
        self.assertEqual(Rating.objects.filter(resource=r).count(), 2)
        r = fresh(r)
        self.assertEqual(r.rating_count, 2)
        self.assertAlmostEqual(r.avg_rating, 4.0)
        self.assertAlmostEqual(r.rating_score, 3.4)
        self.rate(self.bob, r, 1)  # changing a rating updates the summary
        self.assertAlmostEqual(fresh(r).avg_rating, 2.0)

    def test_invalid_values_rejected(self):
        r = self.approved()
        for bad in ("0", "6", "x", "", "-1", "3.5"):
            self.rate(self.bob, r, bad)
        self.assertEqual(Rating.objects.count(), 0)
        with self.assertRaises(InteractionError):
            services.rate_resource(self.bob, r, 9)

    def test_remove_rating(self):
        r = self.approved()
        self.rate(self.bob, r, 4, "ok")
        self.client.post(reverse("interactions:remove_rating", args=[r.pk]))
        self.assertEqual(Rating.objects.count(), 0)
        self.assertEqual(Review.objects.count(), 0)
        self.assertEqual(fresh(r).rating_count, 0)
        self.assertEqual(fresh(r).rating_score, 0)

    def test_highest_rated_sort_uses_confidence(self):
        a, b, c = self.approved(title="AAA"), self.approved(title="BBB"), self.approved(title="CCC")
        for i in range(3):
            services.rate_resource(self.voter(f"v{i}"), a, 5)   # three 5s -> 4.0
        services.rate_resource(self.voter("solo"), b, 5)         # one 5   -> 3.5
        self.client.force_login(self.bob)
        resp = self.client.get(reverse("resources:browse"), {"sort": "rated"})
        self.assertEqual([x.title for x in resp.context["page"].object_list], ["AAA", "BBB", "CCC"])
        self.assertContains(resp, "Highest rated")


class ReviewTests(InteractionFixture):
    def test_review_text_is_escaped(self):
        r = self.approved()
        services.rate_resource(self.bob, r, 4, "<script>alert(1)</script> good")
        self.client.force_login(self.lecturer)
        html = self.client.get(reverse("resources:detail", args=[r.pk])).content.decode()
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html)

    def test_review_shows_name_never_email(self):
        r = self.approved()
        services.rate_resource(self.bob, r, 4, "Helpful")
        self.client.force_login(self.lecturer)
        html = self.client.get(reverse("resources:detail", args=[r.pk])).content.decode()
        self.assertIn("bob", html)
        self.assertNotIn("bob@example.com", html)

    def test_clearing_text_removes_review_but_keeps_rating(self):
        r = self.approved()
        services.rate_resource(self.bob, r, 4, "Nice")
        services.rate_resource(self.bob, r, 4, "")
        self.assertEqual(Review.objects.count(), 0)
        self.assertEqual(Rating.objects.count(), 1)

    def test_too_long_review_rejected(self):
        r = self.approved()
        with self.assertRaises(InteractionError):
            services.rate_resource(self.bob, r, 4, "x" * 1001)

    def test_only_moderators_hide_and_restore_and_it_is_audited(self):
        r = self.approved()
        services.rate_resource(self.bob, r, 2, "Rude words")
        review = Review.objects.get()
        self.client.force_login(self.lecturer)
        self.assertEqual(self.client.post(reverse("interactions:hide_review", args=[review.pk])).status_code, 403)
        self.client.force_login(self.bob)
        self.assertEqual(self.client.post(reverse("interactions:hide_review", args=[review.pk])).status_code, 403)
        self.client.force_login(self.mod)
        self.client.post(reverse("interactions:hide_review", args=[review.pk]))
        review.refresh_from_db()
        self.assertTrue(review.is_hidden)
        self.assertTrue(AuditLog.objects.filter(action="review.hide", actor=self.mod).exists())
        self.client.post(reverse("interactions:restore_review", args=[review.pk]))
        review.refresh_from_db()
        self.assertFalse(review.is_hidden)
        self.assertTrue(AuditLog.objects.filter(action="review.restore").exists())

    def test_hidden_review_visibility_and_stays_hidden_after_edit(self):
        r = self.approved()
        services.rate_resource(self.bob, r, 2, "Rude words")
        review = Review.objects.get()
        services.hide_review(review, self.mod)
        url = reverse("resources:detail", args=[r.pk])
        self.client.force_login(self.lecturer)
        self.assertNotIn("Rude words", self.client.get(url).content.decode())
        self.client.force_login(self.mod)
        self.assertIn("Rude words", self.client.get(url).content.decode())
        services.rate_resource(self.bob, r, 2, "Still rude, edited")  # editing must not un-hide
        review.refresh_from_db()
        self.assertTrue(review.is_hidden)
        self.client.force_login(self.lecturer)
        self.assertNotIn("Still rude", self.client.get(url).content.decode())

    def test_detail_shows_reason_instead_of_form_when_blocked(self):
        r = self.approved()
        self.client.force_login(self.alice)  # uploader
        html = self.client.get(reverse("resources:detail", args=[r.pk])).content.decode()
        self.assertIn("cannot rate your own upload", html)
        self.assertNotIn("Submit rating", html)
