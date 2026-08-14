from django.db import models
from django.db.models.deletion import ProtectedError
from django.utils import timezone


UNCATEGORIZED_NAME = "Uncategorized"


class Category(models.Model):
    """Lookup of allowed content categories for the active taxonomy pack."""

    name = models.TextField(unique=True)
    created_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "content_categories"
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name

    def delete(self, using=None, keep_parents=False):
        if self.name == UNCATEGORIZED_NAME:
            raise ProtectedError("Uncategorized cannot be deleted.", [self])
        return super().delete(using=using, keep_parents=keep_parents)


# Back-compat alias for imports that still say Committee.
Committee = Category


def get_uncategorized() -> Category:
    """Sentinel row for deleted desks and unmatched names. Used by on_delete=SET."""
    obj, _created = Category.objects.get_or_create(
        name=UNCATEGORIZED_NAME,
        defaults={"created_at": timezone.now()},
    )
    return obj


def get_uncategorized_id() -> int:
    """PK for ForeignKey.default (schema editor cannot take a model instance)."""
    return get_uncategorized().pk


def resolve_category(name: str | None) -> Category:
    """Match a display name to a Category row; otherwise Uncategorized."""
    stripped = (name or "").strip()
    if stripped:
        row = Category.objects.filter(name=stripped).first()
        if row:
            return row
        row = Category.objects.filter(name__iexact=stripped).first()
        if row:
            return row
    return get_uncategorized()


def category_name(obj) -> str:
    """Display name for an Article or Transcript with a category FK."""
    if getattr(obj, "category_id", None) and obj.category:
        return obj.category.name
    return ""
