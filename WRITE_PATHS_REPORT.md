# Complete image_data Write Paths Report

## Paths That UPDATE image_data In Place (Same Art ID)

### 1. PATCH /api/image/{art_id}/regenerate
**Files:**
- Route: `django-ninja/backend/api/ops/images.py:63-79`
- Handler: `django-ninja/backend/api/routes/images.py:183-260`
- Database (SQLite): `django-ninja/backend/app/data/create_database.py:1964-2000`
- Database (Postgres): `django-ninja/backend/app/data/postgres_database.py:907-923`

**Flow:**
```python
# Line 183-260
def regenerate_art_image(art_id: int, ...):
    art = db.get_art_by_id(art_id)  # Fetch existing
    # Generate new image bytes...
    success = db.update_art_image(
        art_id=art_id,              # SAME ID
        image_data=image_data,      # NEW BYTES
        ...
    )
```

**Database implementation (Postgres):**
```python
# postgres_database.py:907-923
def update_art_image(self, art_id: int, prompt: str, image_data: bytes, ...):
    updates = {"prompt": prompt or "", "image_data": image_data}
    # ... add other fields ...
    return bool(Art.objects.filter(id=art_id).update(**updates))
```

**Type:** IN-PLACE UPDATE (same art_id, new image_data)
**Trigger:** User/admin calls PATCH endpoint to regenerate image

---

### 2. Django Admin Manual Edit
**File:** `django-ninja/backend/api/admin.py:320-358`

**Admin class:**
```python
@admin.register(Art)
class ArtAdmin(admin.ModelAdmin):
    # ...
    readonly_fields = ("id", "image_byte_size")  # image_data NOT readonly
    
    fieldsets = (
        # ...
        ("Binary", {
            "classes": ("collapse",),
            "fields": ("image_byte_size", "image_data"),  # EDITABLE
        }),
    )
```

**Type:** IN-PLACE UPDATE via Django admin change form
**Trigger:** Admin user edits art record and saves new image_data
**Mechanism:** Django ORM `.save()` on existing model instance

---

### 3. Migration: update_or_create
**File:** `django-ninja/backend/api/management/commands/migrate_sqlite_to_postgres.py:628`

```python
# Line 628
_, created = Art.objects.update_or_create(id=row_id, defaults=defaults)
```

Where `defaults` includes:
```python
defaults = {
    # ... other fields ...
    "image_data": image_data,  # Line 606-608
    # ...
}
```

**Type:** IN-PLACE UPDATE if art row with that ID exists
**Trigger:** `python manage.py migrate_sqlite_to_postgres` command
**Note:** Re-running migration can overwrite existing art

---

### 4. QuerySet.update() Calls (Bypasses Model Save)

**Migration 0006:** `django-ninja/backend/api/migrations/0006_article_tone_and_type_fks.py:78`
```python
Article.objects.filter(pk=article.pk).update(
    tone_fk_id=tone_id,
    article_type_fk_id=type_id,
)
```

**Migration 0009:** `django-ninja/backend/api/migrations/0009_anchor_transcript_youtube_id_fk.py:33`
```python
Anchor.objects.filter(pk=anchor.pk).update(transcript_id=legacy_youtube_id)
```

**Migration 0013:** `django-ninja/backend/api/migrations/0013_article_transcript_category_fk.py:44,48`
```python
Article.objects.filter(pk=article.pk).update(category_fk_id=...)
Transcript.objects.filter(pk=transcript.pk).update(category_fk_id=...)
```

**Migration 0014:** `django-ninja/backend/api/migrations/0014_article_youtube_id_fk.py:32`
```python
Article.objects.filter(pk=article.pk).update(youtube_id=yid)
```

**normalize_categories command:** `django-ninja/backend/api/management/commands/normalize_categories.py:126,130`
```python
Article.objects.filter(pk=pk).update(category_id=...)
Transcript.objects.filter(pk=pk).update(category_id=...)
```

**Type:** IN-PLACE UPDATE (bypasses model save signals and auto_now)
**Note:** These don't update image_data, but demonstrate that `.update()` calls bypass auto_now timestamps

---

## Paths That CREATE New Art (New IDs)

### 1. POST /image/generate/{artist_name}/{article_id}
**File:** `django-ninja/backend/api/routes/images.py:53-126`

```python
# Line 80-86: Checks for existing art, refuses if found
cursor.execute("SELECT id FROM art WHERE article_id = ?", (article_id,))
existing_art = cursor.fetchone()
if existing_art:
    return {"error": "Article already has art..."}

# Line 110: Creates NEW art
art_id = db.add_art(
    image_data=image_data,
    article_id=article_id,
    ...
)
```

**Type:** NEW ROW (new art_id)

---

### 2. POST /image/generate/batch/{artist_name}/{amount}
**File:** `django-ninja/backend/api/routes/images.py:17-50`

Calls `pipeline.run_image_batch()` which only creates new art.

**Type:** NEW ROW (new art_id per image)

---

### 3. Comics Generation
**File:** `django-ninja/backend/api/comics.py:336-347`

```python
# Line 336
art = Art.objects.create(
    artist_name=...,
    title=...,
    image_data=_image_bytes(drawn["image_url"]),
    ...
)
```

**Type:** NEW ROW (one per comic panel)

---

### 4. Pipeline Service
**File:** `django-ninja/backend/app/services/pipeline_service.py:2038-2049`

```python
art_id = db.add_art(
    prompt=image_result["prompt_used"],
    image_data=image_data,
    ...
)
```

**Type:** NEW ROW (new art_id)

---

## Critical Findings for Cache Safety

### Problem: QuerySet.update() Bypasses auto_now

Django's `auto_now=True` on `updated_at` fields **ONLY fires on model `.save()`**. It does NOT fire on:
- `Art.objects.filter(...).update(...)` (QuerySet update)
- Bulk operations
- Raw SQL

**Impact on our write paths:**
1. ✅ `regenerate_art_image()` → calls `Art.objects.filter(id=art_id).update(...)` → **BYPASSES auto_now**
2. ✅ Django admin → calls `art_instance.save()` → **TRIGGERS auto_now** ✓
3. ✅ Migration `update_or_create()` → may call `.save()` on update → **TRIGGERS auto_now** ✓

### Solution Requirements

For versioning to work reliably, we MUST:
1. Add `updated_at` field to Art model
2. **Explicitly set `updated_at=timezone.now()` in `update_art_image()` QuerySet.update() call**
3. Use `updated_at` for cache versioning and Last-Modified/ETag headers
4. Test that regeneration increments the version

---

## How Articles Reference Art

**File:** `django-ninja/backend/api/models/article.py:149-155`

```python
def image_url_for_api(self) -> str:
    art = self.primary_artwork()
    if not art:
        return ""
    if art.image_url:
        return art.image_url
    return f"/api/image/{art.pk}"  # <- NO VERSION PARAM
```

**Current behavior:** Article → art FK → static `/api/image/{id}` URL

**Required change:** Append `?v=<updated_at_timestamp>` or hash

---

## Summary

### IN-PLACE UPDATE paths (3):
1. `PATCH /api/image/{art_id}/regenerate` (via QuerySet.update) ⚠️ bypasses auto_now
2. Django admin edit (via model.save) ✓ triggers auto_now
3. Migration update_or_create (may trigger auto_now) ✓ triggers auto_now

### NEW ROW paths (4):
1. `POST /image/generate` (creates only)
2. Batch generation (creates only)
3. Comics (creates only)
4. Pipeline service (creates only)

### Critical for Implementation:
- **Must explicitly set `updated_at` in QuerySet.update() calls**
- Cannot rely solely on `auto_now=True`
- Primary in-place update path (`regenerate_art_image`) uses QuerySet.update()
