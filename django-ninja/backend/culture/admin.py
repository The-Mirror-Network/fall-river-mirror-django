"""Django admin for Culture / People."""

from __future__ import annotations

from django import forms
from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from django.forms.models import BaseInlineFormSet
from django.http import HttpResponse
from django.urls import path, reverse
from django.utils import timezone
from django.utils.html import format_html

# Importing api.admin ensures the custom EmailOrUsernameAdminSite is installed
# before @admin.register binds models (culture is listed after api in INSTALLED_APPS).
import api.admin  # noqa: F401

from culture.common import (
    ALLOWED_PHOTO_TYPES,
    PHOTO_MAX_BYTES,
    detect_image_content_type,
)
from culture.models import INFLUENCER_MIN_FOLLOWERS, Person, PersonSocialAccount


class PersonAdminForm(forms.ModelForm):
    photo_upload = forms.FileField(
        required=False,
        label="Upload photo",
        help_text="JPEG, PNG, or WebP up to 5 MB.",
    )
    remove_photo = forms.BooleanField(
        required=False,
        label="Remove photo",
    )

    class Meta:
        model = Person
        fields = "__all__"

    def clean(self):
        cleaned = super().clean()
        upload = cleaned.get("photo_upload")
        if upload:
            data = upload.read()
            if len(data) > PHOTO_MAX_BYTES:
                raise ValidationError(
                    {
                        "photo_upload": (
                            f"Photo must be {PHOTO_MAX_BYTES // (1024 * 1024)} MB or smaller."
                        )
                    }
                )
            content_type = detect_image_content_type(data)
            if content_type is None or content_type not in ALLOWED_PHOTO_TYPES:
                raise ValidationError(
                    {"photo_upload": "Photo must be a JPEG, PNG, or WebP file."}
                )
            cleaned["_photo_bytes"] = data
            cleaned["_photo_content_type"] = content_type
        return cleaned

    def _post_clean(self):
        # Model.full_clean runs before inlines save. Defer the 5k guard so
        # same-save social accounts (and a new person's first accounts) count.
        self.instance._defer_publish_guard = True
        super()._post_clean()

    def save(self, commit=True):
        instance: Person = super().save(commit=False)
        if self.cleaned_data.get("remove_photo"):
            instance.photo_data = None
            instance.photo_content_type = ""
            instance.photo_updated_at = None
        photo_bytes = self.cleaned_data.get("_photo_bytes")
        if photo_bytes is not None:
            instance.photo_data = photo_bytes
            instance.photo_content_type = self.cleaned_data["_photo_content_type"]
            instance.photo_updated_at = timezone.now()
        if commit:
            instance.save()
            self.save_m2m()
        return instance


class PersonChangelistForm(forms.ModelForm):
    """list_editable form — still enforces the influencer 5k publish guard."""

    class Meta:
        model = Person
        fields = ("is_published", "sort_order")

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("is_published"):
            person = self.instance
            person.is_published = True
            reason = person.publish_block_reason()
            if reason:
                raise ValidationError({"is_published": reason})
        return cleaned


def _posted_flag(data, name: str) -> bool:
    value = data.get(name)
    return value in ("on", "true", "True", "1", True)


def _inline_accounts_for_threshold(formset: BaseInlineFormSet) -> list[dict]:
    accounts = []
    for form in formset.forms:
        data = getattr(form, "cleaned_data", None) or {}
        if not data or data.get("DELETE"):
            continue
        if not data.get("platform") and not data.get("url"):
            continue
        accounts.append(data)
    return accounts


def _threshold_block_from_accounts(
    *,
    category: str,
    allow_under_threshold: bool,
    accounts: list[dict],
) -> str | None:
    if category != Person.Category.INFLUENCER:
        return None
    if allow_under_threshold:
        return None
    counts = [
        row.get("follower_count")
        for row in accounts
        if row.get("follower_count") is not None
    ]
    max_count = max(counts) if counts else None
    if max_count is not None and max_count >= INFLUENCER_MIN_FOLLOWERS:
        return None
    if not accounts:
        detail = "no social accounts on file"
    else:
        parts = []
        for row in accounts:
            platform = row.get("platform") or "account"
            label = dict(PersonSocialAccount.Platform.choices).get(
                platform, platform
            )
            count = row.get("follower_count")
            if count is None:
                parts.append(f"{label}: no count")
            else:
                parts.append(f"{label}: {count:,}")
        detail = "; ".join(parts)
    return (
        f"Influencers need at least {INFLUENCER_MIN_FOLLOWERS:,} followers "
        f"on one platform (or tick allow under threshold). On file: {detail}."
    )


class PersonSocialAccountFormSet(BaseInlineFormSet):
    """Validate the influencer 5k rule against accounts on this save."""

    def clean(self):
        super().clean()
        if any(self.errors):
            return
        if not _posted_flag(self.data, "is_published"):
            return
        category = self.data.get("category") or getattr(
            self.instance, "category", ""
        )
        reason = _threshold_block_from_accounts(
            category=category,
            allow_under_threshold=_posted_flag(
                self.data, "allow_under_threshold"
            ),
            accounts=_inline_accounts_for_threshold(self),
        )
        if reason:
            raise ValidationError(reason)


class PersonSocialAccountInline(admin.TabularInline):
    model = PersonSocialAccount
    formset = PersonSocialAccountFormSet
    extra = 1
    fields = (
        "platform",
        "handle",
        "url",
        "follower_count",
        "follower_count_as_of",
        "sort_order",
    )
    ordering = ("sort_order", "platform")


@admin.register(Person)
class PersonAdmin(admin.ModelAdmin):
    form = PersonAdminForm
    list_display = (
        "photo_thumb",
        "name",
        "category",
        "known_for",
        "connection",
        "is_published",
        "follower_check",
        "sort_order",
        "updated_at",
    )
    list_display_links = ("name",)
    list_editable = ("is_published", "sort_order")
    list_filter = ("is_published", "category", "connection")
    search_fields = (
        "name",
        "slug",
        "known_for",
        "short_bio",
        "social_accounts__handle",
    )
    prepopulated_fields = {"slug": ("name",)}
    readonly_fields = (
        "created_at",
        "updated_at",
        "published_at",
        "photo_preview",
    )
    ordering = ("sort_order", "name")
    inlines = (PersonSocialAccountInline,)
    actions = ("publish_selected", "unpublish_selected")
    list_select_related = ()

    fieldsets = (
        (
            "Basics",
            {
                "fields": (
                    "name",
                    "slug",
                    "category",
                    "known_for",
                    "short_bio",
                    "years",
                )
            },
        ),
        (
            "Fall River connection",
            {
                "fields": ("connection", "connection_note"),
            },
        ),
        (
            "Photo",
            {
                "fields": (
                    "photo_preview",
                    "photo_upload",
                    "remove_photo",
                    "photo_credit",
                )
            },
        ),
        (
            "Publishing",
            {
                "fields": (
                    "is_published",
                    "published_at",
                    "sort_order",
                    "allow_under_threshold",
                    "override_reason",
                )
            },
        ),
        (
            "Internal notes",
            {
                "classes": ("collapse",),
                "fields": ("source_urls", "editorial_note", "seed_key"),
            },
        ),
        (
            "Timestamps",
            {
                "classes": ("collapse",),
                "fields": ("created_at", "updated_at"),
            },
        ),
    )

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("social_accounts")

    def get_changelist_form(self, request, **kwargs):
        return PersonChangelistForm

    @admin.display(description="Photo")
    def photo_thumb(self, obj: Person) -> str:
        if not obj.photo_data:
            return "—"
        url = reverse("admin:culture_person_photo", args=[obj.pk])
        if obj.photo_updated_at:
            url = f"{url}?v={int(obj.photo_updated_at.timestamp())}"
        return format_html(
            '<img src="{}" alt="" style="height:40px;width:40px;object-fit:cover;" />',
            url,
        )

    @admin.display(description="Photo preview")
    def photo_preview(self, obj: Person) -> str:
        if not obj.pk or not obj.photo_data:
            return "No photo uploaded."
        url = reverse("admin:culture_person_photo", args=[obj.pk])
        if obj.photo_updated_at:
            url = f"{url}?v={int(obj.photo_updated_at.timestamp())}"
        return format_html(
            '<img src="{}" alt="" style="max-height:180px;max-width:180px;object-fit:cover;" />',
            url,
        )

    @admin.display(description="5k check")
    def follower_check(self, obj: Person) -> str:
        return obj.follower_check_label()

    def get_urls(self):
        urls = super().get_urls()
        custom = [
            path(
                "<path:object_id>/photo/",
                self.admin_site.admin_view(self.staff_photo_view),
                name="culture_person_photo",
            ),
        ]
        return custom + urls

    def staff_photo_view(self, request, object_id):
        person = Person.objects.filter(pk=object_id).first()
        if person is None or not person.photo_data:
            return HttpResponse(status=404)
        content_type = person.photo_content_type or "application/octet-stream"
        return HttpResponse(bytes(person.photo_data), content_type=content_type)

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        # Fresh row from the DB so prefetch caches cannot hide inline edits.
        person = Person.objects.get(pk=form.instance.pk)
        if person.is_published:
            reason = person.publish_block_reason()
            if reason:
                person.is_published = False
                person.save(update_fields=["is_published", "updated_at"])
                self.message_user(request, reason, level=messages.ERROR)

    def save_formset(self, request, form, formset, change):
        instances = formset.save(commit=False)
        for obj in formset.deleted_objects:
            obj.delete()
        for instance in instances:
            instance.full_clean()
            instance.save()
        formset.save_m2m()

    @admin.action(description="Publish selected")
    def publish_selected(self, request, queryset):
        published = 0
        skipped = []
        for person in queryset.prefetch_related("social_accounts"):
            if person.is_published:
                continue
            reason = person.publish_block_reason()
            if reason:
                skipped.append(f"{person.name}: {reason}")
                continue
            person.is_published = True
            if person.published_at is None:
                person.published_at = timezone.now()
            person.save()
            published += 1
        if published:
            self.message_user(
                request,
                f"Published {published} person(s).",
                level=messages.SUCCESS,
            )
        for note in skipped:
            self.message_user(request, f"Skipped — {note}", level=messages.WARNING)

    @admin.action(description="Unpublish selected")
    def unpublish_selected(self, request, queryset):
        updated = queryset.filter(is_published=True).update(is_published=False)
        self.message_user(request, f"Unpublished {updated} person(s).")


@admin.register(PersonSocialAccount)
class PersonSocialAccountAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "person",
        "platform",
        "handle",
        "follower_count",
        "follower_count_as_of",
        "sort_order",
    )
    list_filter = ("platform",)
    search_fields = ("handle", "url", "person__name")
    raw_id_fields = ("person",)
