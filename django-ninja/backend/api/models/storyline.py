"""Storyline desk models: civic questions built from anchors only."""

from __future__ import annotations

from django.db import models
from pgvector.django import HnswIndex, VectorField

from api.models.anchor import Anchor
from api.rag_constants import DEFAULT_EMBEDDING_MODEL, EMBEDDING_DIMENSIONS


SENSITIVITY_TAGS: tuple[str, ...] = (
    "immigration",
    "race_ethnicity",
    "religion",
    "abortion",
    "guns",
    "partisan_elections",
    "national_politics",
    "police_shootings",
    "named_crimes",
)
SENSITIVITY_TAG_SET = frozenset(SENSITIVITY_TAGS)

# Comic skip list = full taxonomy (spec §4.5 / §7.2).
COMIC_SENSITIVITY_SKIP = SENSITIVITY_TAG_SET


class Storyline(models.Model):
    """One open civic question with a cast and a dated trail of anchors."""

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        DORMANT = "dormant", "Dormant"
        RESOLVED = "resolved", "Resolved"
        MERGED = "merged", "Merged"

    class CreatedBy(models.TextChoices):
        DESK = "desk", "Desk"
        MANUAL = "manual", "Manual"

    slug = models.SlugField(max_length=120, unique=True)
    title = models.TextField()
    question = models.TextField()
    summary = models.TextField(blank=True, default="")
    cast = models.JSONField(default=list, blank=True)
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.OPEN,
        db_index=True,
    )
    status_reason = models.TextField(blank=True, default="")
    status_changed_at = models.DateTimeField(null=True, blank=True)
    current_chapter = models.PositiveIntegerField(default=1)
    first_anchor_date = models.DateField(null=True, blank=True)
    last_anchor_date = models.DateField(null=True, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    dormant_at = models.DateTimeField(null=True, blank=True)
    merged_into = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="merged_from",
    )
    sensitivity_tags = models.JSONField(default=list, blank=True)
    centroid_embedding = VectorField(
        dimensions=EMBEDDING_DIMENSIONS, null=True, blank=True
    )
    summary_embedding = VectorField(
        dimensions=EMBEDDING_DIMENSIONS, null=True, blank=True
    )
    embedding_model = models.TextField(blank=True, default=DEFAULT_EMBEDDING_MODEL)
    locked_fields = models.JSONField(default=list, blank=True)
    created_by = models.CharField(
        max_length=16,
        choices=CreatedBy.choices,
        default=CreatedBy.DESK,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "storylines"
        ordering = ["-last_anchor_date", "-id"]
        indexes = [
            models.Index(fields=["status", "last_anchor_date"]),
            HnswIndex(
                name="storylines_centroid_hnsw",
                fields=["centroid_embedding"],
                m=16,
                ef_construction=64,
                opclasses=["vector_cosine_ops"],
            ),
            HnswIndex(
                name="storylines_summary_hnsw",
                fields=["summary_embedding"],
                m=16,
                ef_construction=64,
                opclasses=["vector_cosine_ops"],
            ),
        ]

    def __str__(self) -> str:
        return f"Storyline {self.pk}: {self.title}"


class StorylineDeskRun(models.Model):
    """One desk invocation; cost ledger per run."""

    class Trigger(models.TextChoices):
        PIPELINE = "pipeline", "Pipeline"
        COMMAND = "command", "Command"
        BACKFILL = "backfill", "Backfill"
        MANUAL = "manual", "Manual"

    class Status(models.TextChoices):
        RUNNING = "running", "Running"
        DONE = "done", "Done"
        FAILED = "failed", "Failed"
        DRY_RUN = "dry_run", "Dry run"

    trigger = models.CharField(max_length=16, choices=Trigger.choices)
    youtube_ids = models.JSONField(default=list, blank=True)
    anchors_considered = models.PositiveIntegerField(default=0)
    anchors_processed = models.PositiveIntegerField(default=0)
    llm_calls = models.PositiveIntegerField(default=0)
    input_tokens = models.PositiveIntegerField(default=0)
    output_tokens = models.PositiveIntegerField(default=0)
    thinking_tokens = models.PositiveIntegerField(default=0)
    embedding_calls = models.PositiveIntegerField(default=0)
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.RUNNING,
    )
    error = models.TextField(blank=True, default="")
    report = models.JSONField(default=dict, blank=True)
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "storyline_desk_runs"
        ordering = ["-started_at"]

    def __str__(self) -> str:
        return f"DeskRun {self.pk} ({self.trigger}/{self.status})"


class StorylineAnchor(models.Model):
    """Dated trail entry linking an anchor to a storyline."""

    class Relation(models.TextChoices):
        OPENS = "opens", "Opens"
        CONTINUES = "continues", "Continues"
        ESCALATES = "escalates", "Escalates"
        RESOLVES = "resolves", "Resolves"
        REOPENS = "reopens", "Reopens"
        CONTRADICTS = "contradicts", "Contradicts"

    class AttachedBy(models.TextChoices):
        DESK = "desk", "Desk"
        MANUAL = "manual", "Manual"

    storyline = models.ForeignKey(
        Storyline,
        on_delete=models.CASCADE,
        related_name="anchor_links",
    )
    anchor = models.ForeignKey(
        Anchor,
        on_delete=models.PROTECT,
        related_name="storyline_links",
    )
    chapter_number = models.PositiveIntegerField(default=1)
    meeting_date = models.DateField(null=True, blank=True)
    relation = models.CharField(
        max_length=16,
        choices=Relation.choices,
        default=Relation.CONTINUES,
    )
    attached_by = models.CharField(
        max_length=16,
        choices=AttachedBy.choices,
        default=AttachedBy.DESK,
    )
    confidence = models.FloatField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    duplicate_of = models.ForeignKey(
        Anchor,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="storyline_duplicates",
    )
    note = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "storyline_anchors"
        ordering = ["meeting_date", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["storyline", "anchor"],
                name="uniq_storyline_anchor",
            ),
        ]

    def __str__(self) -> str:
        return f"StorylineAnchor storyline={self.storyline_id} anchor={self.anchor_id}"


class StorylineChapter(models.Model):
    storyline = models.ForeignKey(
        Storyline,
        on_delete=models.CASCADE,
        related_name="chapters",
    )
    number = models.PositiveIntegerField()
    title = models.TextField(blank=True, default="")
    opened_on = models.DateField(null=True, blank=True)
    closed_on = models.DateField(null=True, blank=True)
    opening_reason = models.TextField(blank=True, default="")
    closing_reason = models.TextField(blank=True, default="")

    class Meta:
        db_table = "storyline_chapters"
        ordering = ["number"]
        constraints = [
            models.UniqueConstraint(
                fields=["storyline", "number"],
                name="uniq_storyline_chapter_number",
            ),
        ]

    def __str__(self) -> str:
        return f"Chapter {self.number} of storyline {self.storyline_id}"


class StorylineEvent(models.Model):
    """Append-only event log for a storyline."""

    class Kind(models.TextChoices):
        CREATED = "created", "Created"
        ANCHOR_ATTACHED = "anchor_attached", "Anchor attached"
        ANCHOR_DETACHED = "anchor_detached", "Anchor detached"
        RESOLVED = "resolved", "Resolved"
        REOPENED = "reopened", "Reopened"
        DORMANT = "dormant", "Dormant"
        WOKEN = "woken", "Woken"
        SPLIT = "split", "Split"
        MERGED_IN = "merged_in", "Merged in"
        MERGED_AWAY = "merged_away", "Merged away"
        LINKED = "linked", "Linked"
        RETAGGED = "retagged", "Retagged"
        TAG_ADDED = "tag_added", "Tag added"
        TAG_REMOVED = "tag_removed", "Tag removed"
        EDITED = "edited", "Edited"
        CANDIDATE_DISMISSED = "candidate_dismissed", "Candidate dismissed"
        DUPLICATE_ATTACHED = "duplicate_attached", "Duplicate attached"
        PROPOSAL = "proposal", "Proposal"

    storyline = models.ForeignKey(
        Storyline,
        on_delete=models.CASCADE,
        related_name="events",
    )
    kind = models.CharField(max_length=32, choices=Kind.choices)
    chapter_number = models.PositiveIntegerField(null=True, blank=True)
    anchor = models.ForeignKey(
        Anchor,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="storyline_events",
    )
    related_storyline = models.ForeignKey(
        Storyline,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="related_events",
    )
    reason = models.TextField(blank=True, default="")
    actor = models.CharField(max_length=128, blank=True, default="desk")
    desk_run = models.ForeignKey(
        StorylineDeskRun,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="events",
    )
    payload = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "storyline_events"
        ordering = ["created_at", "id"]

    def __str__(self) -> str:
        return f"StorylineEvent {self.kind} on {self.storyline_id}"


class StorylineLink(models.Model):
    class Kind(models.TextChoices):
        PARENT_CHILD = "parent_child", "Parent/child"
        SPLIT = "split", "Split"
        MERGE = "merge", "Merge"

    class CreatedBy(models.TextChoices):
        DESK = "desk", "Desk"
        MANUAL = "manual", "Manual"

    from_storyline = models.ForeignKey(
        Storyline,
        on_delete=models.CASCADE,
        related_name="links_from",
    )
    to_storyline = models.ForeignKey(
        Storyline,
        on_delete=models.CASCADE,
        related_name="links_to",
    )
    kind = models.CharField(max_length=16, choices=Kind.choices)
    reason = models.TextField(blank=True, default="")
    created_by = models.CharField(
        max_length=16,
        choices=CreatedBy.choices,
        default=CreatedBy.DESK,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "storyline_links"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["from_storyline", "to_storyline", "kind"],
                name="uniq_storyline_link",
            ),
        ]

    def __str__(self) -> str:
        return (
            f"Link {self.kind}: {self.from_storyline_id} → {self.to_storyline_id}"
        )


class AnchorStorylineState(models.Model):
    """Per-anchor desk bookkeeping; candidate pool is state=candidate."""

    class State(models.TextChoices):
        PENDING = "pending", "Pending"
        CANDIDATE = "candidate", "Candidate"
        ASSIGNED = "assigned", "Assigned"
        DISMISSED = "dismissed", "Dismissed"
        PARKED = "parked", "Parked"
        DUPLICATE = "duplicate", "Duplicate"

    anchor = models.OneToOneField(
        Anchor,
        on_delete=models.CASCADE,
        related_name="storyline_state",
    )
    state = models.CharField(
        max_length=16,
        choices=State.choices,
        default=State.PENDING,
        db_index=True,
    )
    processed_at = models.DateTimeField(null=True, blank=True)
    desk_run = models.ForeignKey(
        StorylineDeskRun,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="anchor_states",
    )
    best_similarity = models.FloatField(null=True, blank=True)
    note = models.TextField(blank=True, default="")

    class Meta:
        db_table = "anchor_storyline_states"
        ordering = ["-id"]

    def __str__(self) -> str:
        return f"AnchorState {self.anchor_id}={self.state}"
