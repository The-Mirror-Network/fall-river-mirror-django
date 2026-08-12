from django.db import models


class Committee(models.Model):
    name = models.TextField(unique=True)
    created_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "committees"
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name
