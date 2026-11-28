# Image Cache Safety Investigation Report

## Executive Summary

**CRITICAL FINDING:** The `immutable` cache directive is **NOT SAFE** for `/api/image/{art_id}` responses.

The owner is correct: art metadata stays (same art row/ID gets new image bytes) when regenerating images via the `PATCH /api/image/{art_id}/regenerate` endpoint.

## Evidence: Code Paths That Update image_data In Place

### 1. API Endpoint: PATCH /api/image/{art_id}/regenerate
**File:** `django-ninja/backend/api/routes/images.py:183-260`
**Route:** Registered in `django-ninja/backend/api/ops/images.py:63-79`

```python
@router.patch("/image/{art_id}/regenerate")
def image_regenerate(request, art_id: int, artist_name: Artist, ...):
    # Calls regenerate_art_image()
```

**Function:** `regenerate_art_image(art_id, ...)`
- Line 198: Fetches existing art by ID
- Line 234: Generates NEW image with LLM
- Line 235: **Updates SAME art_id with new image_data**
  ```python
  success = db.update_art_image(
      art_id=art_id,
      prompt=image_result["prompt_used"],
      image_data=image_data,  # NEW bytes
      ...
  )
  ```

**Database method:** `update_art_image(art_id, prompt, image_data, ...)`

#### SQLite implementation (`app/data/create_database.py:1964-2000`):
```python
def update_art_image(self, art_id: int, prompt: str, image_data: bytes, ...):
    self.cursor.execute(
        """UPDATE art 
           SET prompt = ?, image_data = ?, medium = ?, aesthetic = ?, model = ?
           WHERE id = ?""",
        (prompt, image_data, medium, aesthetic, model, art_id),
    )
    self.conn.commit()
```

#### Postgres implementation (`app/data/postgres_database.py:907-923`):
```python
def update_art_image(self, art_id: int, prompt: str, image_data: bytes, ...):
    updates = {"prompt": prompt or "", "image_data": image_data}
    # ...
    return bool(Art.objects.filter(id=art_id).update(**updates))
```

**Impact:** When a user calls `PATCH /api/image/123/regenerate`, the same URL `/api/image/123` now returns DIFFERENT bytes, but browsers/CDNs with `immutable` cached the old bytes for 30 days.

---

### 2. Django Admin Interface
**File:** `django-ninja/backend/api/admin.py:320-358`

The `ArtAdmin` class exposes `image_data` as an editable field (line 355, in "Binary" fieldset). Users can manually edit and save art records through Django admin, replacing `image_data` on the same ID.

**Readonly fields:** Only `id` and `image_byte_size` are read-only.
**Editable fields:** `image_data`, `prompt`, `title`, `artist_name`, etc.

**Impact:** Admin users can upload new image_data to existing art IDs via Django's change form.

---

### 3. Migration Command: update_or_create
**File:** `django-ninja/backend/api/management/commands/migrate_sqlite_to_postgres.py:628`

```python
_, created = Art.objects.update_or_create(id=row_id, defaults=defaults)
```

When migrating SQLite → Postgres, if an art row with that ID already exists, `update_or_create` updates it (including `image_data` in `defaults`).

**Impact:** Re-running migration can overwrite existing art image_data.

---

## How Articles Reference Art

**File:** `django-ninja/backend/api/models/article.py:130-155`

Articles use a **foreign key** to art and generate image URLs dynamically:

```python
def primary_artwork(self):
    """Latest artwork with stored image bytes or an external URL."""
    return (
        Art.objects.filter(article_id=self.pk)
        .filter(Q(image_data__isnull=False) | ~Q(image_url=""))
        .only("id", "image_url", "article_id")
        .order_by("-id")
        .first()
    )

def image_url_for_api(self) -> str:
    art = self.primary_artwork()
    if not art:
        return ""
    if art.image_url:
        return art.image_url
    return f"/api/image/{art.pk}"  # <- Uses art.pk (same ID forever)
```

**Key fact:** The article stores the **art FK relationship**, not a versioned URL. When art is regenerated, the article still points to the same art ID, now serving different bytes.

---

## Art Model: No updated_at Field

**File:** `django-ninja/backend/api/models/art.py:1-44`

```python
class Art(models.Model):
    # ... fields ...
    created_at = models.DateTimeField(null=True, blank=True)
    
    # NO updated_at field!
```

**Impact:** 
- Current PR uses `created_at` for `Last-Modified` header
- When `image_data` is updated, `created_at` does NOT change
- `Last-Modified` header remains stale after regeneration

---

## Paths That Create NEW Art (Safe)

These paths create new art rows with new IDs (would be safe for immutable cache):

1. **`POST /image/generate/{artist_name}/{article_id}`** (`api/routes/images.py:53-126`)
   - Checks for existing art, refuses if found (line 80-86)
   - Creates NEW art row (line 110: `db.add_art(...)`)

2. **`POST /image/generate/batch/{artist_name}/{amount}`** (`api/routes/images.py:17-50`)
   - Calls pipeline batch, which only creates new art

3. **Comics generation** (`api/comics.py:336-347`)
   - `Art.objects.create(...)` for each panel (new IDs)

4. **Pipeline service** (`app/services/pipeline_service.py:2038-2049`)
   - Only creates art via `db.add_art(...)`, never updates

---

## Conclusion: immutable Is NOT Safe

The `immutable` cache directive tells browsers and CDNs that the response will **never** change. This is false for `/api/image/{art_id}` because:

1. **PATCH /api/image/{art_id}/regenerate** updates `image_data` in place
2. **Django admin** allows manual `image_data` updates on existing IDs
3. **Migration command** can overwrite art via `update_or_create`
4. **No `updated_at` field** means `Last-Modified` doesn't track changes

**Result:** Stale images cached for 30 days after regeneration.

---

## Fix Options

### Option 1: Add Cache-Busting Version Parameter (Recommended)
**Keep immutable, make URLs unique per version.**

#### Implementation:
1. Add `updated_at = models.DateTimeField(auto_now=True)` to Art model
2. Add migration: `python manage.py makemigrations`
3. Update `Article.image_url_for_api()` to append version:
   ```python
   def image_url_for_api(self) -> str:
       art = self.primary_artwork()
       if not art:
           return ""
       if art.image_url:
           return art.image_url
       version = int(art.updated_at.timestamp()) if art.updated_at else art.id
       return f"/api/image/{art.pk}?v={version}"
   ```
4. Update image endpoint to ignore `v` param (or validate it for 304 responses)
5. Keep `Cache-Control: public, max-age=2592000, immutable`

**Pros:**
- Fast (long-lived cache with immutable)
- URLs change when art regenerated
- Existing cached images remain valid (old URL ≠ new URL)

**Cons:**
- Requires schema migration (add updated_at)
- Articles must regenerate image URLs after art regeneration
- Astro frontend may cache article JSON (needs investigation)

---

### Option 2: Drop immutable, Use ETag/Last-Modified with Revalidation
**Moderate max-age, require revalidation.**

#### Implementation:
1. Add `updated_at = models.DateTimeField(auto_now=True)` to Art model
2. Update cache headers:
   ```python
   response["Cache-Control"] = "public, max-age=86400, must-revalidate"  # 1 day
   response["Last-Modified"] = http_date(art.updated_at.timestamp())
   response["ETag"] = f'"{art.id}-{int(art.updated_at.timestamp())}"'
   ```
3. Handle `If-None-Match` / `If-Modified-Since` for 304 responses

**Pros:**
- Browsers revalidate after 1 day (or on reload)
- 304 Not Modified responses are lightweight
- No URL changes needed

**Cons:**
- More frequent revalidation requests (network overhead)
- Requires handling conditional requests
- Still needs `updated_at` field

---

### Option 3: Short max-age + no-cache (Safest, Slowest)
**Always revalidate, no long-lived cache.**

#### Implementation:
```python
response["Cache-Control"] = "public, max-age=0, must-revalidate"
if art.created_at:
    response["Last-Modified"] = http_date(art.created_at.timestamp())
```

**Pros:**
- No stale images ever
- No schema changes needed (can use created_at)
- Simple implementation (already in PR for dev mode)

**Cons:**
- Poor Lighthouse score (defeats the purpose of issue #10)
- Full image bytes on every page load
- High bandwidth and latency

---

### Option 4: Disallow In-Place Updates (Breaking Change)
**Force regeneration to create new art IDs.**

#### Implementation:
1. Remove `PATCH /api/image/{art_id}/regenerate` endpoint
2. Change admin to make `image_data` readonly after creation
3. Create `POST /image/regenerate/{article_id}` that:
   - Deletes old art
   - Creates new art with new ID
   - Updates article FK (or use `Article.primary_artwork()` logic)

**Pros:**
- Makes immutable truly safe
- Simplifies reasoning about cache

**Cons:**
- **Breaking change** (removes existing API endpoint)
- Breaks workflows that expect stable art IDs
- Article FKs need updating (or rely on order_by=-id)

---

## Recommended Solution

**Option 1 (Cache-Busting Version Parameter)** is the best balance:
- Keeps long-lived immutable cache (Lighthouse score)
- Safe when art regenerated (new URL)
- Minimal breaking changes (just URL format)

**Changes required:**
1. Add `updated_at` field to Art model + migration
2. Modify `Article.image_url_for_api()` to append `?v=<timestamp>`
3. Test that Astro frontend handles versioned URLs
4. Keep existing PR's cache headers unchanged

**Alternative:** If adding `updated_at` is too invasive, use `?v=<created_at_timestamp>` initially, and increment a counter in a new `version` integer field when regenerated. But `updated_at` is cleaner and standard Django practice.
