from django.contrib import admin

from api.models import (
    Anchor,
    Art,
    Article,
    ArticleType,
    Category,
    FactCheckRemoval,
    Journalist,
    SpellingCorrection,
    Tone,
    Transcript,
    VideoQueue,
)
from api.models.category import UNCATEGORIZED_NAME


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
    readonly_fields = ("id", "youtube_id")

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
            {"fields": ("embedded_at", "embedding_id")},
        ),
    )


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
    readonly_fields = ("slug",)
