"""Culture People: models, 5k rule, admin photo upload, API, seed command."""

from __future__ import annotations

from datetime import date
from io import StringIO

from django.contrib.admin.sites import site
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from culture.admin import PersonAdmin, PersonAdminForm
from culture.common import detect_image_content_type
from culture.models import INFLUENCER_MIN_FOLLOWERS, Person, PersonSocialAccount
from culture.seed_data import STARTER_PEOPLE

User = get_user_model()

# Minimal valid JPEG (1x1).
_JPEG = (
    b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    b"\xff\xdb\x00C\x00\x08\x06\x06\x07\x06\x05\x08\x07\x07\x07\t\t"
    b"\x08\n\x0c\x14\r\x0c\x0b\x0b\x0c\x19\x12\x13\x0f\x14\x1d\x1a"
    b"\x1f\x1e\x1d\x1a\x1c\x1c $.\' \",#\x1c\x1c(7),01444\x1f\'9=82<.342"
    b"\xff\xc0\x00\x0b\x08\x00\x01\x00\x01\x01\x01\x11\x00"
    b"\xff\xc4\x00\x1f\x00\x00\x01\x05\x01\x01\x01\x01\x01\x01\x00\x00"
    b"\x00\x00\x00\x00\x00\x00\x01\x02\x03\x04\x05\x06\x07\x08\t\n\x0b"
    b"\xff\xc4\x00\xb5\x10\x00\x02\x01\x03\x03\x02\x04\x03\x05\x05\x04\x04"
    b"\x00\x00\x01}\x01\x02\x03\x00\x04\x11\x05\x12!1A\x06\x13Qa\x07\"q"
    b"\x142\x81\x91\xa1\x08#B\xb1\xc1\x15R\xd1\xf0$3br\x82\t\n\x16\x17"
    b"\x18\x19\x1a%&\'()*456789:CDEFGHIJSTUVWXYZcdefghijstuvwxyz"
    b"\x83\x84\x85\x86\x87\x88\x89\x8a\x92\x93\x94\x95\x96\x97\x98\x99"
    b"\x9a\xa2\xa3\xa4\xa5\xa6\xa7\xa8\xa9\xaa\xb2\xb3\xb4\xb5\xb6\xb7"
    b"\xb8\xb9\xba\xc2\xc3\xc4\xc5\xc6\xc7\xc8\xc9\xca\xd2\xd3\xd4\xd5"
    b"\xd6\xd7\xd8\xd9\xda\xe1\xe2\xe3\xe4\xe5\xe6\xe7\xe8\xe9\xea\xf1"
    b"\xf2\xf3\xf4\xf5\xf6\xf7\xf8\xf9\xfa\xff\xda\x00\x08\x01\x01\x00"
    b"\x00?\x00\xfb\xd5\x1f\xff\xd9"
)
_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\x0f"
    b"\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82"
)
_WEBP = (
    b"RIFF\x1a\x00\x00\x00WEBPVP8 \x0e\x00\x00\x00"
    b"\x30\x01\x00\x9d\x01\x2a\x01\x00\x01\x00\x02\x00\x34\x25\xa4\x00\x03\x70\x00\xfe\xfb\xfd\x50\x00"
)


def _person(**overrides) -> Person:
    defaults = {
        "name": "Test Person",
        "slug": "test-person",
        "category": Person.Category.FAMOUS,
        "known_for": "Testing",
        "short_bio": "A test person.",
        "connection": Person.Connection.BORN,
    }
    defaults.update(overrides)
    return Person.objects.create(**defaults)


class PersonModelTests(TestCase):
    def test_default_unpublished_and_slug_unique(self):
        a = _person(slug="same-slug")
        self.assertFalse(a.is_published)
        with self.assertRaises(Exception):
            _person(name="Other", slug="same-slug")

    def test_social_account_unique_per_person_platform_handle(self):
        person = _person()
        PersonSocialAccount.objects.create(
            person=person,
            platform=PersonSocialAccount.Platform.TIKTOK,
            handle="@a",
            url="https://www.tiktok.com/@a",
        )
        with self.assertRaises(Exception):
            PersonSocialAccount.objects.create(
                person=person,
                platform=PersonSocialAccount.Platform.TIKTOK,
                handle="@a",
                url="https://www.tiktok.com/@a",
            )

    def test_follower_as_of_required_when_count_set(self):
        person = _person(slug="as-of-person", name="As Of Person")
        account = PersonSocialAccount(
            person=person,
            platform=PersonSocialAccount.Platform.INSTAGRAM,
            handle="@b",
            url="https://instagram.com/b",
            follower_count=100,
        )
        with self.assertRaises(ValidationError):
            account.full_clean()


class InfluencerThresholdTests(TestCase):
    def test_draft_influencer_saves_without_counts(self):
        person = _person(
            name="Influencer Draft",
            slug="influencer-draft",
            category=Person.Category.INFLUENCER,
            is_published=False,
        )
        person.full_clean()

    def test_publish_influencer_without_5k_refused(self):
        person = _person(
            name="Low Followers",
            slug="low-followers",
            category=Person.Category.INFLUENCER,
        )
        PersonSocialAccount.objects.create(
            person=person,
            platform=PersonSocialAccount.Platform.TIKTOK,
            handle="@low",
            url="https://www.tiktok.com/@low",
            follower_count=100,
            follower_count_as_of=date(2026, 12, 30),
        )
        person.is_published = True
        with self.assertRaises(ValidationError):
            person.full_clean()

    def test_publish_influencer_with_5k_ok(self):
        person = _person(
            name="Enough Followers",
            slug="enough-followers",
            category=Person.Category.INFLUENCER,
        )
        PersonSocialAccount.objects.create(
            person=person,
            platform=PersonSocialAccount.Platform.TIKTOK,
            handle="@ok",
            url="https://www.tiktok.com/@ok",
            follower_count=INFLUENCER_MIN_FOLLOWERS,
            follower_count_as_of=date(2026, 12, 30),
        )
        person.is_published = True
        person.full_clean()
        person.save()
        self.assertTrue(person.is_published)
        self.assertIsNotNone(person.published_at)

    def test_override_allows_publish(self):
        person = _person(
            name="Override",
            slug="override-person",
            category=Person.Category.INFLUENCER,
            allow_under_threshold=True,
            override_reason="Local figure Ronald wants listed",
        )
        person.is_published = True
        person.full_clean()
        person.save()
        self.assertTrue(person.is_published)

    def test_famous_publishes_without_counts(self):
        person = _person(is_published=True)
        person.full_clean()
        person.save()
        self.assertEqual(person.follower_check_label(), "n/a")


class PhotoHelpersTests(TestCase):
    def test_detect_image_types(self):
        self.assertEqual(detect_image_content_type(_JPEG), "image/jpeg")
        self.assertEqual(detect_image_content_type(_PNG), "image/png")
        self.assertEqual(detect_image_content_type(_WEBP), "image/webp")
        self.assertIsNone(detect_image_content_type(b"not-an-image"))

    def test_admin_form_accepts_jpeg_rejects_other(self):
        form = PersonAdminForm(
            data={
                "name": "Photo Person",
                "slug": "photo-person",
                "category": Person.Category.FAMOUS,
                "known_for": "Photos",
                "short_bio": "Bio",
                "connection": Person.Connection.BORN,
                "is_published": False,
                "sort_order": 0,
                "allow_under_threshold": False,
            },
            files={
                "photo_upload": SimpleUploadedFile(
                    "x.jpg", _JPEG, content_type="image/jpeg"
                )
            },
        )
        self.assertTrue(form.is_valid(), form.errors)
        person = form.save()
        self.assertEqual(person.photo_content_type, "image/jpeg")
        self.assertTrue(person.photo_data)

        bad = PersonAdminForm(
            data={
                "name": "Bad Photo",
                "slug": "bad-photo",
                "category": Person.Category.FAMOUS,
                "known_for": "Photos",
                "short_bio": "Bio",
                "connection": Person.Connection.BORN,
                "is_published": False,
                "sort_order": 0,
                "allow_under_threshold": False,
            },
            files={
                "photo_upload": SimpleUploadedFile(
                    "x.gif", b"GIF89a", content_type="image/gif"
                )
            },
        )
        self.assertFalse(bad.is_valid())


class PersonAdminActionTests(TestCase):
    def test_bulk_publish_skips_failing_influencers(self):
        staff = User.objects.create_superuser("admin", "a@example.com", "pw")
        famous = _person(name="Famous", slug="famous-ok", is_published=False)
        influencer = _person(
            name="Influencer",
            slug="inf-skip",
            category=Person.Category.INFLUENCER,
        )
        admin = PersonAdmin(Person, site)
        request = type("Req", (), {"user": staff})()
        # message_user is used by the action
        admin.message_user = lambda *a, **k: None  # type: ignore[method-assign]
        qs = Person.objects.filter(pk__in=[famous.pk, influencer.pk])
        admin.publish_selected(request, qs)
        famous.refresh_from_db()
        influencer.refresh_from_db()
        self.assertTrue(famous.is_published)
        self.assertFalse(influencer.is_published)

    def test_admin_change_page_loads(self):
        staff = User.objects.create_superuser("admin2", "b@example.com", "pw")
        person = _person()
        self.client.force_login(staff)
        url = reverse("admin:culture_person_change", args=[person.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Social accounts")

    def _admin_payload(self, person: Person | None = None, **overrides):
        data = {
            "name": "New Influencer",
            "slug": "new-influencer",
            "category": Person.Category.INFLUENCER,
            "known_for": "Local videos",
            "short_bio": "Bio",
            "years": "",
            "connection": Person.Connection.BORN,
            "connection_note": "",
            "photo_credit": "",
            "sort_order": 0,
            "override_reason": "",
            "source_urls": "",
            "editorial_note": "",
            "seed_key": "",
            "social_accounts-TOTAL_FORMS": "1",
            "social_accounts-INITIAL_FORMS": "0",
            "social_accounts-MIN_NUM_FORMS": "0",
            "social_accounts-MAX_NUM_FORMS": "1000",
            "social_accounts-0-platform": PersonSocialAccount.Platform.TIKTOK,
            "social_accounts-0-handle": "@newinf",
            "social_accounts-0-url": "https://www.tiktok.com/@newinf",
            "social_accounts-0-follower_count": "5000",
            "social_accounts-0-follower_count_as_of": "2026-12-30",
            "social_accounts-0-sort_order": "0",
            "_save": "Save",
        }
        if person is not None:
            data.update(
                {
                    "name": person.name,
                    "slug": person.slug,
                    "category": person.category,
                    "known_for": person.known_for,
                    "short_bio": person.short_bio,
                    "connection": person.connection,
                    "social_accounts-INITIAL_FORMS": str(
                        person.social_accounts.count()
                    ),
                }
            )
        data.update(overrides)
        return data

    def test_add_published_influencer_with_5k_account_in_same_save(self):
        staff = User.objects.create_superuser("admin-add", "add@example.com", "pw")
        self.client.force_login(staff)
        response = self.client.post(
            reverse("admin:culture_person_add"),
            self._admin_payload(is_published="on"),
        )
        self.assertEqual(response.status_code, 302, response.content[:500])
        person = Person.objects.get(slug="new-influencer")
        self.assertTrue(person.is_published)
        self.assertEqual(person.social_accounts.count(), 1)

    def test_edit_publish_uses_same_save_follower_count(self):
        staff = User.objects.create_superuser("admin-edit", "edit@example.com", "pw")
        person = _person(
            name="Rising Star",
            slug="rising-star",
            category=Person.Category.INFLUENCER,
        )
        account = PersonSocialAccount.objects.create(
            person=person,
            platform=PersonSocialAccount.Platform.TIKTOK,
            handle="@rising",
            url="https://www.tiktok.com/@rising",
            follower_count=100,
            follower_count_as_of=date(2026, 12, 30),
        )
        self.client.force_login(staff)
        response = self.client.post(
            reverse("admin:culture_person_change", args=[person.pk]),
            self._admin_payload(
                person,
                is_published="on",
                **{
                    "social_accounts-0-id": str(account.pk),
                    "social_accounts-0-person": str(person.pk),
                    "social_accounts-0-handle": "@rising",
                    "social_accounts-0-url": "https://www.tiktok.com/@rising",
                    "social_accounts-0-follower_count": "8000",
                },
            ),
        )
        self.assertEqual(response.status_code, 302, getattr(response, "content", b"")[:800])
        person.refresh_from_db()
        account.refresh_from_db()
        self.assertEqual(account.follower_count, 8000)
        self.assertTrue(person.is_published)

    def test_deleting_qualifying_account_is_refused_while_published(self):
        staff = User.objects.create_superuser("admin-del", "del@example.com", "pw")
        person = _person(
            name="Drop Count",
            slug="drop-count",
            category=Person.Category.INFLUENCER,
            is_published=True,
            allow_under_threshold=False,
        )
        account = PersonSocialAccount.objects.create(
            person=person,
            platform=PersonSocialAccount.Platform.TIKTOK,
            handle="@drop",
            url="https://www.tiktok.com/@drop",
            follower_count=9000,
            follower_count_as_of=date(2026, 12, 30),
        )
        self.client.force_login(staff)
        response = self.client.post(
            reverse("admin:culture_person_change", args=[person.pk]),
            self._admin_payload(
                person,
                is_published="on",
                **{
                    "social_accounts-0-id": str(account.pk),
                    "social_accounts-0-person": str(person.pk),
                    "social_accounts-0-handle": "@drop",
                    "social_accounts-0-url": "https://www.tiktok.com/@drop",
                    "social_accounts-0-follower_count": "9000",
                    "social_accounts-0-DELETE": "on",
                },
            ),
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Influencers need at least 5,000 followers")
        person.refresh_from_db()
        self.assertTrue(person.is_published)
        self.assertEqual(person.social_accounts.count(), 1)

    def test_add_published_influencer_without_accounts_shows_error(self):
        staff = User.objects.create_superuser("admin-new", "new@example.com", "pw")
        self.client.force_login(staff)
        response = self.client.post(
            reverse("admin:culture_person_add"),
            self._admin_payload(
                is_published="on",
                **{
                    "social_accounts-0-platform": "",
                    "social_accounts-0-handle": "",
                    "social_accounts-0-url": "",
                    "social_accounts-0-follower_count": "",
                    "social_accounts-0-follower_count_as_of": "",
                },
            ),
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Influencers need at least 5,000 followers")
        self.assertFalse(Person.objects.filter(slug="new-influencer").exists())


class CultureApiTests(TestCase):
    def setUp(self):
        self.published = _person(
            name="Published Star",
            slug="published-star",
            category=Person.Category.FAMOUS,
            is_published=True,
            short_bio="Public bio",
            source_urls="https://example.com/secret",
            editorial_note="Internal only",
            photo_data=_JPEG,
            photo_content_type="image/jpeg",
        )
        self.draft = _person(
            name="Draft Star",
            slug="draft-star",
            is_published=False,
            photo_data=_JPEG,
            photo_content_type="image/jpeg",
        )
        self.influencer = _person(
            name="Pub Influencer",
            slug="pub-influencer",
            category=Person.Category.INFLUENCER,
            is_published=True,
            allow_under_threshold=True,
            override_reason="test",
        )

    def test_list_only_published(self):
        response = self.client.get("/api/culture/people")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Cache-Control"], "public, max-age=60")
        body = response.json()
        slugs = {row["slug"] for row in body}
        self.assertIn("published-star", slugs)
        self.assertIn("pub-influencer", slugs)
        self.assertNotIn("draft-star", slugs)
        for row in body:
            self.assertNotIn("source_urls", row)
            self.assertNotIn("editorial_note", row)
            self.assertNotIn("override_reason", row)

    def test_category_filter(self):
        response = self.client.get("/api/culture/people?category=influencer")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(all(r["category"] == "influencer" for r in body))

    def test_detail_and_draft_404(self):
        ok = self.client.get("/api/culture/people/published-star")
        self.assertEqual(ok.status_code, 200)
        payload = ok.json()
        self.assertEqual(payload["short_bio"], "Public bio")
        self.assertNotIn("source_urls", payload)
        missing = self.client.get("/api/culture/people/draft-star")
        self.assertEqual(missing.status_code, 404)

    def test_public_photo_draft_404(self):
        ok = self.client.get("/api/culture/people/published-star/photo")
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok["Content-Type"], "image/jpeg")
        draft = self.client.get("/api/culture/people/draft-star/photo")
        self.assertEqual(draft.status_code, 404)

    def test_staff_photo_requires_staff(self):
        denied = self.client.get(
            f"/api/culture/admin/people/{self.draft.pk}/photo"
        )
        self.assertEqual(denied.status_code, 403)
        staff = User.objects.create_superuser("staff3", "c@example.com", "pw")
        self.client.force_login(staff)
        ok = self.client.get(
            f"/api/culture/admin/people/{self.draft.pk}/photo"
        )
        self.assertEqual(ok.status_code, 200)


class SeedCommandTests(TestCase):
    def test_dry_run_writes_nothing(self):
        call_command("seed_culture_people", stdout=StringIO())
        self.assertEqual(Person.objects.count(), 0)

    def test_apply_creates_drafts_and_is_idempotent(self):
        call_command("seed_culture_people", "--apply", stdout=StringIO())
        self.assertEqual(Person.objects.count(), len(STARTER_PEOPLE))
        self.assertFalse(Person.objects.filter(is_published=True).exists())
        person = Person.objects.get(seed_key="emeril-lagasse")
        person.known_for = "Edited by Ronald"
        person.save()
        call_command("seed_culture_people", "--apply", stdout=StringIO())
        self.assertEqual(Person.objects.count(), len(STARTER_PEOPLE))
        person.refresh_from_db()
        self.assertEqual(person.known_for, "Edited by Ronald")

    def test_starter_batch_has_seventeen(self):
        self.assertEqual(len(STARTER_PEOPLE), 17)
        influencers = [
            p for p in STARTER_PEOPLE if p["category"] == Person.Category.INFLUENCER
        ]
        self.assertEqual(len(influencers), 3)
