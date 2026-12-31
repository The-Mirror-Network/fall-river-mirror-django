import json

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.http import HttpResponse, HttpResponseForbidden
from django.urls import path, reverse
from django.utils.html import escape, format_html
from django.utils.safestring import mark_safe

from django import forms
from django.contrib import messages
from django.utils import timezone

from api.admin_site import EmailOrUsernameAdminSite
from api.models import (
    AgendaChunk,
    Anchor,
    AnchorStorylineState,
    ApiClientToken,
    ApiClientTokenAudit,
    Art,
    Article,
    ArticleType,
    Category,
    ComicRun,
    ComicRunPanel,
    ComicSeries,
    FactCheckRemoval,
    Journalist,
    MeetingMinuteChunk,
    PipelineDebugLog,
    PipelineDebugLogArchive,
    SocialIdentity,
    SpellingCorrection,
    Storyline,
    StorylineAnchor,
    StorylineChapter,
    StorylineDeskRun,
    StorylineEvent,
    StorylineLink,
    Tone,
    Transcript,
    TranscriptChunk,
    UserProfile,
    VideoQueue,
)
from api.models.api_client_token import (
    DEFAULT_TOKEN_SCOPES,
    SCOPE_CATALOG,
    SCOPE_COMICS_PUBLISH,
    generate_token_plaintext,
    normalize_scopes,
)
from api.models.category import UNCATEGORIZED_NAME
from app.agent_kit.utility_classes.run_logging import decompress_payload_bytes

_PAYLOAD_PREVIEW_CAP = 256 * 1024  # 256 KiB

User = get_user_model()

# Replace default admin site with custom site
admin.site = EmailOrUsernameAdminSite()
admin.sites.site = admin.site


class UserProfileInline(admin.StackedInline):
    model = UserProfile
    can_delete = False
    fk_name = "user"


class UserAdmin(BaseUserAdmin):
    inlines = (UserProfileInline,)
    list_display = (
        "username",
        "email",
        "on_mailing_list",
        "asked_about_list",
        "last_login",
        "is_staff",
    )
    list_filter = BaseUserAdmin.list_filter + (
        "profile__is_subscribed",
        "profile__mailing_asked",
    )
    list_select_related = ("profile",)

    @admin.display(boolean=True, description="On mailing list", ordering="profile__is_subscribed")
    def on_mailing_list(self, user):
        profile = getattr(user, "profile", None)
        return bool(profile and profile.is_subscribed)

    @admin.display(boolean=True, description="Asked about the list", ordering="profile__mailing_asked")
    def asked_about_list(self, user):
        profile = getattr(user, "profile", None)
        return bool(profile and profile.mailing_asked)


# Register User with custom admin
admin.site.register(User, UserAdmin)


@admin.register(SocialIdentity)
class SocialIdentityAdmin(admin.ModelAdmin):
    list_display = ("id", "provider", "email", "display_name", "user")
    list_filter = ("provider",)
    search_fields = ("email", "display_name", "subject", "user__username", "user__email")
    raw_id_fields = ("user",)


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "user",
        "email",
        "is_subscribed",
        "mailing_asked",
        "last_sign_in",
        "stripe_customer_id",
    )
    list_filter = ("is_subscribed", "mailing_asked")
    list_select_related = ("user",)
    search_fields = ("user__username", "user__email", "stripe_customer_id")

    @admin.display(description="Email", ordering="user__email")
    def email(self, profile):
        return profile.user.email

    @admin.display(description="Last sign-in", ordering="user__last_login")
    def last_sign_in(self, profile):
        return profile.user.last_login
    raw_id_fields = ("user",)


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "created_at")
    search_fields = ("name",)
    ordering = ("name",)

    def has_delete_permission(self, request, obj=None):
        if obj is not None and obj.name == UNCATEGORIZED_NAME:
            return False
        return super().has_delete_permission(request, obj)

    def delete_queryset(self, request, queryset):
        queryset.exclude(name=UNCATEGORIZED_NAME).delete()


@admin.register(Transcript)
class TranscriptAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "youtube_id",
        "category",
        "meeting_date",
        "video_title",
        "video_channel",
        "video_duration_formatted",
        "view_count",
        "fetch_date",
        "model",
    )
    list_filter = ("category", "video_channel", "model")
    search_fields = ("youtube_id", "video_title", "category__name", "meeting_date", "video_channel")
    ordering = ("-id",)
    readonly_fields = ("id",)
    fieldsets = (
        (
            None,
            {
                "fields": (
                    "id",
                    "youtube_id",
                    "category",
                    "meeting_date",
                    "video_title",
                    "video_channel",
                ),
            },
        ),
        (
            "Dates",
            {"fields": ("yt_published_date", "fetch_date")},
        ),
        (
            "Video stats",
            {
                "fields": (
                    "video_duration_seconds",
                    "video_duration_formatted",
                    "view_count",
                    "like_count",
                    "comment_count",
                ),
            },
        ),
        (
            "Fetch metadata",
            {"fields": ("model",)},
        ),
        (
            "Transcript text",
            {"classes": ("collapse",), "fields": ("content",)},
        ),
    )


@admin.register(Journalist)
class JournalistAdmin(admin.ModelAdmin):
    list_display = ("id", "full_name", "first_name", "last_name", "created_at")
    search_fields = ("full_name", "first_name", "last_name")
    ordering = ("full_name",)


@admin.register(Tone)
class ToneAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "created_at")
    search_fields = ("name",)
    ordering = ("name",)


@admin.register(ArticleType)
class ArticleTypeAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "created_at")
    search_fields = ("name",)
    ordering = ("name",)


@admin.register(VideoQueue)
class VideoQueueAdmin(admin.ModelAdmin):
    list_display = ("id", "youtube_id", "transcript_available")
    list_filter = ("transcript_available",)
    search_fields = ("youtube_id",)
    ordering = ("id",)


@admin.register(Anchor)
class AnchorAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "youtube_id",
        "transcript",
        "doc_type",
        "anchor_headline",
        "timestamp_string",
        "extractor_name",
        "created_at",
    )
    list_filter = ("doc_type", "roll_call_type", "extractor_name")
    search_fields = (
        "transcript__youtube_id",
        "run_id",
        "anchor_headline",
        "anchor_text",
    )
    ordering = ("-id",)
    readonly_fields = ("id", "youtube_id", "embedding")

    @admin.display(description="youtube_id", ordering="transcript")
    def youtube_id(self, obj: Anchor) -> str:
        return obj.youtube_id or "—"

    fieldsets = (
        (
            None,
            {
                "fields": (
                    "id",
                    "youtube_id",
                    "transcript",
                    "run_id",
                    "doc_type",
                    "extractor_name",
                    "model",
                    "created_at",
                ),
            },
        ),
        (
            "Anchor content",
            {
                "fields": (
                    "timestamp_string",
                    "timestamp_seconds",
                    "anchor_headline",
                    "anchor_text",
                    "text_to_embed",
                    "fact_check_note",
                ),
            },
        ),
        (
            "Vote / roll call",
            {
                "fields": (
                    "has_official_vote",
                    "roll_call_type",
                    "has_official_roll_call",
                    "has_voting_roll_call",
                    "has_attendance_roll_call",
                ),
            },
        ),
        (
            "Vector store",
            {"fields": ("embedded_at", "embedding_id", "embedding_model", "embedding")},
        ),
    )


@admin.register(TranscriptChunk)
class TranscriptChunkAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "transcript",
        "chunk_index",
        "meeting_date",
        "committee",
        "embedded_at",
    )
    list_filter = ("committee",)
    search_fields = ("text", "transcript__youtube_id", "transcript__video_title")
    ordering = ("transcript_id", "chunk_index")
    readonly_fields = ("id",)


@admin.register(MeetingMinuteChunk)
class MeetingMinuteChunkAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "source_path",
        "meeting_date",
        "committee",
        "page_number",
        "chunk_index",
        "embedded_at",
    )
    list_filter = ("committee",)
    search_fields = ("text", "source_path", "meeting_date")
    ordering = ("source_path", "chunk_index")
    readonly_fields = ("id",)


@admin.register(AgendaChunk)
class AgendaChunkAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "source_path",
        "meeting_date",
        "committee",
        "page_number",
        "chunk_index",
        "embedded_at",
    )
    list_filter = ("committee",)
    search_fields = ("text", "source_path", "meeting_date")
    ordering = ("source_path", "chunk_index")
    readonly_fields = ("id",)


@admin.register(FactCheckRemoval)
class FactCheckRemovalAdmin(admin.ModelAdmin):
    list_display = ("id", "youtube_id", "kind", "run_id", "anchor", "extractor_name", "created_at")
    list_filter = ("kind", "extractor_name")
    search_fields = ("transcript__youtube_id", "run_id", "audit_note", "original_anchor_text")
    ordering = ("-id",)
    readonly_fields = ("id", "youtube_id")

    @admin.display(description="youtube_id", ordering="transcript")
    def youtube_id(self, obj: FactCheckRemoval) -> str:
        return obj.youtube_id or "—"


@admin.register(SpellingCorrection)
class SpellingCorrectionAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "youtube_id",
        "original_term",
        "corrected_term",
        "target_kind",
        "anchor",
        "created_at",
    )
    list_filter = ("target_kind", "extractor_name")
    search_fields = ("transcript__youtube_id", "original_term", "corrected_term", "run_id")
    ordering = ("-id",)
    readonly_fields = ("id", "youtube_id")

    @admin.display(description="youtube_id", ordering="transcript")
    def youtube_id(self, obj: SpellingCorrection) -> str:
        return obj.youtube_id or "—"


@admin.register(Art)
class ArtAdmin(admin.ModelAdmin):
    list_display = ("id", "title", "artist_name", "article", "transcript", "created_at")
    list_filter = ("artist_name", "medium")
    search_fields = ("title", "artist_name", "snippet", "article__title")
    ordering = ("-id",)
    readonly_fields = ("id", "image_byte_size")

    @admin.display(description="image size (bytes)")
    def image_byte_size(self, obj: Art) -> str:
        if not obj.image_data:
            return "—"
        return str(len(obj.image_data))

    fieldsets = (
        (
            None,
            {
                "fields": (
                    "id",
                    "title",
                    "artist_name",
                    "article",
                    "transcript",
                    "created_at",
                ),
            },
        ),
        (
            "Generation",
            {"fields": ("prompt", "medium", "aesthetic", "snippet", "model", "image_url")},
        ),
        (
            "Binary",
            {
                "classes": ("collapse",),
                "fields": ("image_byte_size", "image_data"),
            },
        ),
    )


@admin.register(Article)
class ArticleAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "title",
        "slug",
        "category",
        "journalist",
        "tone",
        "article_type",
        "published_at",
        "youtube_id",
    )
    list_filter = ("category", "tone", "article_type", "journalist")
    search_fields = ("title", "slug", "youtube__youtube_id", "category__name", "transcript__meeting_date")
    ordering = ("-published_at", "-id")
    exclude = ("embedding",)
    readonly_fields = ("slug", "embedded_at", "embedding_model")


@admin.register(PipelineDebugLog)
class PipelineDebugLogAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "environment",
        "youtube_id",
        "kind",
        "label",
        "run_id",
        "pipeline_run_id",
        "article_id",
        "status",
        "created_at",
        "payload_bytes",
        "payload_omitted_reason",
    )
    list_filter = ("environment", "kind", "status", "created_at")
    search_fields = ("youtube_id", "run_id", "label", "pipeline_run_id", "environment")
    ordering = ("-created_at",)
    actions = ("archive_selected", "hard_delete_selected")
    readonly_fields = (
        "id",
        "environment",
        "youtube_id",
        "kind",
        "label",
        "run_id",
        "pipeline_run_id",
        "article_id",
        "status",
        "started_at",
        "created_at",
        "metrics",
        "payload_codec",
        "payload_sha256",
        "payload_bytes",
        "payload_uncompressed_bytes",
        "payload_omitted_reason",
        "payload_preview",
        "download_link",
    )
    exclude = ("payload",)

    def get_queryset(self, request):
        return super().get_queryset(request).defer("payload")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        # Readonly detail view; staff can still open change pages.
        return request.user.is_staff

    @admin.action(description="Archive selected extract/article rows")
    def archive_selected(self, request, queryset):
        from api.management.commands.prune_pipeline_debug_logs import _archive_rows

        qs = queryset.filter(kind__in=("extract", "article"))
        archived, _bytes = _archive_rows(qs)
        self.message_user(
            request,
            f"Archived {archived} extract/article row(s). Metrics rows were skipped.",
        )

    @admin.action(description="Hard-delete selected extract/article rows")
    def hard_delete_selected(self, request, queryset):
        deleted, _ = queryset.filter(kind__in=("extract", "article")).delete()
        self.message_user(
            request,
            f"Deleted {deleted} extract/article row(s). Metrics rows were skipped.",
        )

    def get_urls(self):
        urls = super().get_urls()
        custom = [
            path(
                "<path:object_id>/download-json/",
                self.admin_site.admin_view(self.download_json_view),
                name="api_pipelinedebuglog_download_json",
            ),
        ]
        return custom + urls

    @admin.display(description="payload preview")
    def payload_preview(self, obj: PipelineDebugLog) -> str:
        if obj.kind == "metrics":
            text = json.dumps(obj.metrics or {}, ensure_ascii=False, indent=2, default=str)
            return mark_safe(f"<pre>{escape(text)}</pre>")

        # Deferred on changelist; detail access loads the BYTEA for this row only.
        payload = obj.payload
        if not payload:
            reason = obj.payload_omitted_reason or "empty"
            return f"(no payload: {reason})"

        data = decompress_payload_bytes(bytes(payload), obj.payload_codec or "gzip")
        if data is None:
            return "(failed to decompress payload)"
        text = json.dumps(data, ensure_ascii=False, indent=2, default=str)
        note = ""
        if len(text) > _PAYLOAD_PREVIEW_CAP:
            text = text[:_PAYLOAD_PREVIEW_CAP]
            note = (
                f"\n\n… truncated to {_PAYLOAD_PREVIEW_CAP} characters; "
                "use Download JSON for the full payload."
            )
        return mark_safe(f"<pre>{escape(text + note)}</pre>")

    @admin.display(description="download")
    def download_link(self, obj: PipelineDebugLog) -> str:
        if not obj.pk:
            return "—"
        url = reverse(
            "admin:api_pipelinedebuglog_download_json",
            args=[obj.pk],
        )
        return format_html('<a class="button" href="{}">Download JSON</a>', url)

    def download_json_view(self, request, object_id):
        if not request.user.is_staff:
            return HttpResponseForbidden("Staff only")
        try:
            row = PipelineDebugLog.objects.get(pk=object_id)
        except PipelineDebugLog.DoesNotExist:
            return HttpResponse("Not found", status=404)

        if row.kind == "metrics":
            body = json.dumps(
                row.metrics or {}, ensure_ascii=False, indent=2, default=str
            )
            filename = "metrics.json"
        else:
            if not row.payload:
                return HttpResponse(
                    f"No payload ({row.payload_omitted_reason or 'empty'})",
                    status=404,
                )
            data = decompress_payload_bytes(
                bytes(row.payload), row.payload_codec or "gzip"
            )
            if data is None:
                return HttpResponse("Failed to decompress payload", status=500)
            body = json.dumps(data, ensure_ascii=False, indent=2, default=str)
            ts = ""
            if row.started_at is not None:
                ts = row.started_at.isoformat().replace(":", "-")
            elif row.created_at is not None:
                ts = row.created_at.isoformat().replace(":", "-")
            else:
                ts = "unknown"
            filename = f"{ts}_{row.kind}_{row.label or 'main'}.json"

        response = HttpResponse(body, content_type="application/json")
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        return response

    fieldsets = (
        (
            None,
            {
                "fields": (
                    "id",
                    "environment",
                    "youtube_id",
                    "kind",
                    "label",
                    "run_id",
                    "pipeline_run_id",
                    "article_id",
                    "status",
                    "started_at",
                    "created_at",
                    "download_link",
                ),
            },
        ),
        (
            "Metrics summary",
            {"fields": ("metrics",)},
        ),
        (
            "Payload",
            {
                "fields": (
                    "payload_codec",
                    "payload_sha256",
                    "payload_bytes",
                    "payload_uncompressed_bytes",
                    "payload_omitted_reason",
                    "payload_preview",
                ),
            },
        ),
    )


@admin.register(PipelineDebugLogArchive)
class PipelineDebugLogArchiveAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "original_id",
        "environment",
        "youtube_id",
        "kind",
        "label",
        "pipeline_run_id",
        "archived_at",
        "payload_bytes",
    )
    list_filter = ("environment", "kind", "archived_at")
    search_fields = ("youtube_id", "run_id", "pipeline_run_id", "label", "environment")
    ordering = ("-archived_at",)
    readonly_fields = (
        "id",
        "original_id",
        "environment",
        "youtube_id",
        "kind",
        "label",
        "run_id",
        "pipeline_run_id",
        "article_id",
        "status",
        "started_at",
        "created_at",
        "archived_at",
        "metrics",
        "payload_codec",
        "payload_sha256",
        "payload_bytes",
        "payload_uncompressed_bytes",
        "payload_omitted_reason",
    )
    exclude = ("payload",)

    def get_queryset(self, request):
        return super().get_queryset(request).defer("payload")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return request.user.is_staff


@admin.register(ComicSeries)
class ComicSeriesAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "slug",
        "name",
        "creator_name",
        "artist_name",
        "panel_count",
        "is_active",
        "created_at",
    )
    search_fields = ("slug", "name", "creator_name", "artist_name")
    list_filter = ("is_active",)
    ordering = ("name",)


class ComicRunPanelInline(admin.TabularInline):
    model = ComicRunPanel
    extra = 0
    fields = ("panel_index", "revision", "art", "is_selected", "preview_thumb", "created_at")
    readonly_fields = ("preview_thumb", "created_at")
    ordering = ("panel_index", "-revision")

    @admin.display(description="preview")
    def preview_thumb(self, obj: ComicRunPanel) -> str:
        if not obj.art_id:
            return "—"
        # Link to Art admin (public /api/image 404s for unpublished run art).
        url = reverse("admin:api_art_change", args=[obj.art_id])
        return format_html('<a href="{}">art #{}</a>', url, obj.art_id)


@admin.register(ComicRun)
class ComicRunAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "series",
        "status",
        "script_title",
        "revision",
        "created_at",
        "approved_at",
        "published_at",
    )
    list_filter = ("status", "series", "created_at")
    search_fields = ("script", "error", "series__slug", "series__name")
    ordering = ("-created_at",)
    readonly_fields = (
        "script",
        "storyline",
        "feedback_log",
        "preview_token_hash",
        "preview_token_issued_at",
        "error",
        "source_meta",
        "created_at",
        "updated_at",
        "approved_at",
        "published_at",
    )
    inlines = (ComicRunPanelInline,)
    actions = (
        "approve_selected",
        "reject_selected",
        "request_changes_selected",
        "publish_selected",
        "approve_and_publish_selected",
    )
    change_form_template = None  # actions cover approve/publish; buttons via actions

    @admin.display(description="title")
    def script_title(self, obj: ComicRun) -> str:
        return obj.title or "—"

    def _run_action(self, request, queryset, action_name: str, fn):
        from api.comics import ComicPublishError

        ok = 0
        for run in queryset:
            try:
                fn(run)
                ok += 1
            except ComicPublishError as exc:
                self.message_user(
                    request,
                    f"Run {run.pk}: {exc}",
                    level="error",
                )
        if ok:
            self.message_user(request, f"{action_name} succeeded for {ok} run(s).")

    @admin.action(description="Approve selected (in_review → approved)")
    def approve_selected(self, request, queryset):
        from api.comics import approve_run

        self._run_action(
            request,
            queryset,
            "Approve",
            lambda run: approve_run(run.pk, user=request.user),
        )

    @admin.action(description="Reject selected")
    def reject_selected(self, request, queryset):
        from api.comics import reject_run

        self._run_action(
            request,
            queryset,
            "Reject",
            lambda run: reject_run(run.pk, reason="Rejected in admin", user=request.user),
        )

    @admin.action(description="Request changes (back to draft)")
    def request_changes_selected(self, request, queryset):
        from api.comics import request_changes_run

        self._run_action(
            request,
            queryset,
            "Request changes",
            lambda run: request_changes_run(
                run.pk, feedback="Please revise (admin)", user=request.user
            ),
        )

    @admin.action(description="Publish selected (approved → published)")
    def publish_selected(self, request, queryset):
        from api.comics import publish_run

        self._run_action(
            request,
            queryset,
            "Publish",
            lambda run: publish_run(run.pk),
        )

    @admin.action(description="Approve and publish selected")
    def approve_and_publish_selected(self, request, queryset):
        from api.comics import approve_and_publish

        self._run_action(
            request,
            queryset,
            "Approve and publish",
            lambda run: approve_and_publish(run.pk, user=request.user),
        )


class ApiClientTokenAdminForm(forms.ModelForm):
    scopes = forms.MultipleChoiceField(
        choices=SCOPE_CATALOG,
        widget=forms.CheckboxSelectMultiple,
        required=True,
        help_text="comics:publish is off by default. There is no all-scopes shortcut.",
    )

    class Meta:
        model = ApiClientToken
        fields = ("name", "scopes", "expires_at", "note")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk:
            self.fields["scopes"].initial = normalize_scopes(self.instance.scopes)
        else:
            self.fields["scopes"].initial = list(DEFAULT_TOKEN_SCOPES)
            # Ensure publish stays unchecked even if someone reorders defaults.
            self.fields["scopes"].initial = [
                s for s in self.fields["scopes"].initial if s != SCOPE_COMICS_PUBLISH
            ]

    def clean_scopes(self):
        return normalize_scopes(self.cleaned_data.get("scopes") or [])


@admin.register(ApiClientToken)
class ApiClientTokenAdmin(admin.ModelAdmin):
    form = ApiClientTokenAdminForm
    list_display = (
        "name",
        "token_prefix",
        "scopes_display",
        "expires_at",
        "revoked_at",
        "last_used_at",
        "created_at",
        "created_by",
    )
    list_filter = ("revoked_at", "expires_at", "created_at")
    search_fields = ("name", "token_prefix", "note")
    ordering = ("-created_at",)
    readonly_fields = (
        "token_prefix",
        "token_hash",
        "created_by",
        "created_at",
        "revoked_at",
        "last_used_at",
    )
    actions = ("revoke_selected",)

    def get_fields(self, request, obj=None):
        if obj:
            return (
                "name",
                "token_prefix",
                "scopes",
                "expires_at",
                "revoked_at",
                "last_used_at",
                "created_by",
                "created_at",
                "note",
            )
        return ("name", "scopes", "expires_at", "note")

    @admin.display(description="scopes")
    def scopes_display(self, obj: ApiClientToken) -> str:
        return ", ".join(normalize_scopes(obj.scopes)) or "—"

    def save_model(self, request, obj, form, change):
        obj.scopes = form.cleaned_data.get("scopes") or list(DEFAULT_TOKEN_SCOPES)
        if not change:
            plaintext = generate_token_plaintext()
            obj.assign_plaintext(plaintext)
            obj.created_by = request.user if request.user.is_authenticated else None
            super().save_model(request, obj, form, change)
            request._api_token_plaintext = plaintext  # noqa: SLF001
        else:
            super().save_model(request, obj, form, change)

    def response_add(self, request, obj, post_url_continue=None):
        plaintext = getattr(request, "_api_token_plaintext", None)
        if plaintext:
            self.message_user(
                request,
                (
                    "API token created. Copy it now — it will not be shown again: "
                    f"{plaintext}"
                ),
                level=messages.WARNING,
            )
        return super().response_add(request, obj, post_url_continue=post_url_continue)

    @admin.action(description="Revoke selected tokens")
    def revoke_selected(self, request, queryset):
        now = timezone.now()
        updated = queryset.filter(revoked_at__isnull=True).update(revoked_at=now)
        self.message_user(request, f"Revoked {updated} token(s).")


@admin.register(ApiClientTokenAudit)
class ApiClientTokenAuditAdmin(admin.ModelAdmin):
    list_display = (
        "created_at",
        "action",
        "status",
        "success",
        "actor",
        "token_prefix",
        "token_name",
        "object_type",
        "object_id",
    )
    list_filter = ("success", "status", "action", "created_at")
    search_fields = ("action", "actor", "token_prefix", "token_name", "error")
    ordering = ("-created_at",)
    readonly_fields = (
        "token",
        "token_prefix",
        "token_name",
        "actor",
        "action",
        "object_type",
        "object_id",
        "success",
        "status",
        "error",
        "ip",
        "user_agent",
        "created_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class StorylineAnchorInline(admin.TabularInline):
    model = StorylineAnchor
    extra = 0
    fields = (
        "anchor",
        "chapter_number",
        "meeting_date",
        "relation",
        "is_active",
        "attached_by",
        "confidence",
        "duplicate_of",
        "note",
    )
    raw_id_fields = ("anchor", "duplicate_of")
    show_change_link = True


class StorylineChapterInline(admin.TabularInline):
    model = StorylineChapter
    extra = 0
    fields = (
        "number",
        "title",
        "opened_on",
        "closed_on",
        "opening_reason",
        "closing_reason",
    )


class StorylineLinkInline(admin.TabularInline):
    model = StorylineLink
    fk_name = "from_storyline"
    extra = 0
    fields = ("to_storyline", "kind", "reason", "created_by", "created_at")
    readonly_fields = ("created_at",)
    raw_id_fields = ("to_storyline",)


class StorylineEventInline(admin.TabularInline):
    model = StorylineEvent
    fk_name = "storyline"
    extra = 0
    fields = (
        "kind",
        "chapter_number",
        "anchor",
        "related_storyline",
        "reason",
        "actor",
        "created_at",
    )
    readonly_fields = fields
    can_delete = False
    max_num = 0
    raw_id_fields = ("anchor", "related_storyline")

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Storyline)
class StorylineAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "title",
        "status",
        "current_chapter",
        "last_anchor_date",
        "sensitivity_tags",
        "created_by",
        "updated_at",
    )
    list_filter = ("status", "created_by", "last_anchor_date")
    search_fields = ("title", "question", "summary", "slug")
    ordering = ("-last_anchor_date", "-id")
    readonly_fields = ("created_at", "updated_at", "centroid_embedding", "summary_embedding")
    raw_id_fields = ("merged_into",)
    inlines = (
        StorylineAnchorInline,
        StorylineChapterInline,
        StorylineLinkInline,
        StorylineEventInline,
    )
    actions = (
        "mark_open",
        "mark_resolved",
        "mark_dormant",
        "recompute_centroid_action",
    )

    @admin.action(description="Mark open")
    def mark_open(self, request, queryset):
        from app.agent_kit.agents.storyline_desk.lifecycle import set_status

        for storyline in queryset:
            set_status(
                storyline,
                Storyline.Status.OPEN,
                reason="Marked open in admin",
                actor=f"manual:{request.user}",
                new_chapter=storyline.status == Storyline.Status.RESOLVED,
            )
        self.message_user(request, f"Marked {queryset.count()} storyline(s) open.")

    @admin.action(description="Mark resolved")
    def mark_resolved(self, request, queryset):
        from app.agent_kit.agents.storyline_desk.lifecycle import set_status

        for storyline in queryset:
            set_status(
                storyline,
                Storyline.Status.RESOLVED,
                reason="Marked resolved in admin",
                actor=f"manual:{request.user}",
            )
        self.message_user(request, f"Marked {queryset.count()} storyline(s) resolved.")

    @admin.action(description="Mark dormant")
    def mark_dormant(self, request, queryset):
        from app.agent_kit.agents.storyline_desk.lifecycle import set_status

        for storyline in queryset:
            set_status(
                storyline,
                Storyline.Status.DORMANT,
                reason="Marked dormant in admin",
                actor=f"manual:{request.user}",
            )
        self.message_user(request, f"Marked {queryset.count()} storyline(s) dormant.")

    @admin.action(description="Recompute centroid")
    def recompute_centroid_action(self, request, queryset):
        from app.agent_kit.agents.storyline_desk.lifecycle import recompute_centroid

        for storyline in queryset:
            recompute_centroid(storyline)
        self.message_user(request, f"Recomputed centroid for {queryset.count()} storyline(s).")


@admin.register(AnchorStorylineState)
class AnchorStorylineStateAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "anchor",
        "state",
        "best_similarity",
        "processed_at",
        "desk_run",
    )
    list_filter = ("state",)
    search_fields = ("anchor__anchor_headline", "anchor__anchor_text", "note")
    raw_id_fields = ("anchor", "desk_run")
    actions = ("dismiss_selected", "start_storyline_from_selected")

    @admin.action(description="Dismiss selected candidates")
    def dismiss_selected(self, request, queryset):
        from app.agent_kit.agents.storyline_desk.lifecycle import log_event

        updated = 0
        for row in queryset:
            row.state = AnchorStorylineState.State.DISMISSED
            row.processed_at = timezone.now()
            row.note = (row.note or "") + " | dismissed in admin"
            row.save(update_fields=["state", "processed_at", "note"])
            updated += 1
        self.message_user(request, f"Dismissed {updated} anchor state(s).")

    @admin.action(description="Start storyline from selected candidates")
    def start_storyline_from_selected(self, request, queryset):
        from api.storylines import create_storyline_api

        rows = list(queryset.select_related("anchor"))
        if len(rows) < 1:
            self.message_user(request, "Select at least one candidate.", level=messages.ERROR)
            return
        anchor_ids = [row.anchor_id for row in rows]
        first = rows[0].anchor
        title = (first.anchor_headline or "Manual storyline")[:80]
        question = f"What is happening with: {title}?"
        result = create_storyline_api(
            anchor_ids=anchor_ids,
            title=title,
            question=question,
            actor=f"manual:{request.user}",
        )
        self.message_user(
            request,
            f"Created storyline {result['id']}: {result['title']}",
        )


@admin.register(StorylineDeskRun)
class StorylineDeskRunAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "trigger",
        "status",
        "anchors_considered",
        "anchors_processed",
        "llm_calls",
        "input_tokens",
        "output_tokens",
        "started_at",
        "finished_at",
    )
    list_filter = ("trigger", "status")
    ordering = ("-started_at",)
    readonly_fields = (
        "trigger",
        "youtube_ids",
        "anchors_considered",
        "anchors_processed",
        "llm_calls",
        "input_tokens",
        "output_tokens",
        "thinking_tokens",
        "embedding_calls",
        "status",
        "error",
        "report",
        "started_at",
        "finished_at",
    )

    def has_add_permission(self, request):
        return False

