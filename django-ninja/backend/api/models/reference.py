from django.db import models


class Journalist(models.Model):
    full_name = models.TextField(unique=True)
    first_name = models.TextField(blank=True, default="")
    last_name = models.TextField(blank=True, default="")
    bio = models.TextField(blank=True, default="")
    articles_text = models.TextField(blank=True, default="", db_column="articles")
    description = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "journalists"
        ordering = ["full_name"]

    def __str__(self) -> str:
        return self.full_name


class Tone(models.Model):
    name = models.TextField(unique=True)
    created_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "tones"
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class ArticleType(models.Model):
    name = models.TextField(unique=True)
    created_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "categories"
        ordering = ["name"]
        verbose_name = "article type"
        verbose_name_plural = "article types"

    def __str__(self) -> str:
        return self.name
