# SQLite → Postgres migration plan

Fall River Mirror is moving SQLite (`fr-mirror.db`) into Django ORM + Postgres for the [`django-ninja/`](../django-ninja/) stack.

**Strategy:** vertical slices — each slice adds models, extends the import command, and imports that slice's tables. **Import-only:** copy `fr-mirror.db` from the droplet, import, rebuild static. The two databases are not linked.

Schema source of truth: `create_database.py` (not raw `inspectdb` alone).

---

## Phases

| Phase | Goal | Status |
|-------|------|--------|
| **0** | Stabilize Django + Astro + `django-ninja-dev` compose profile; rebuild script | Done |
| **1–2** | Core content + reference tables in Postgres | Done |
| **3** | Pipeline + RAG tables in Postgres | Done |
| **4** | Schema cleanup (dates, Gutenberg-style art files) | Planned |

---

## Slices

### Slice 1 — Transcript + Article ✅

- Models: `Transcript`, `Article`
- Migrations: `0001_initial`
- Import command: `migrate_sqlite_to_postgres`
- `/api/articles` reads Postgres; Astro homepage shows posts
- ~2,811 transcripts + ~2,797 articles imported
- Generated field: `Article.slug` (`slugify(title)-{id}`)

### Slice 2 — Reference data ✅

- Models: `Journalist`, `Tone`, `ArticleType`, `Committee`
- Migrations: `0002`–`0005`, `0006_article_tone_and_type_fks`
- `Committee` seeded from the legacy site taxonomy ([`api/data/committees.py`](../django-ninja/backend/api/data/committees.py)) — **not** SQLite's legacy `committees` table
- ~2 journalists, 12 tones, 9 article types, 89 committees

**Article FKs (Postgres pointers):**

| Field | Column | Status |
|-------|--------|--------|
| `journalist` | `journalist_id` | ✅ FK |
| `tone` | `tone_id` | ✅ FK (was text; backfilled in `0006`) |
| `article_type` | `article_type_id` | ✅ FK (was text; backfilled in `0006`) |
| `transcript` | `transcript_id` | ✅ FK |
| `category` | `category_id` | ✅ FK (`on_delete` → Uncategorized) |

**Still text on both models:** none for category — Article and Transcript point at `content_categories` (`0013`).

### Slice 3 — Pipeline ops ✅

- Model: `VideoQueue` — `0007_video_queue`
- SQLite table: `video_queue` (~15 rows)
- Columns: `youtube_id` (unique), `transcript_available` (bool)

### Slice 4a — Anchors ✅

- Model: `Anchor` — `0008_anchors`, `0009_anchor_transcript_youtube_id_fk`
- SQLite table: `anchors` (~6,559 rows)
- Linked to transcript via **`ForeignKey(Transcript, to_field="youtube_id")`** — DB column `anchors.youtube_id`
- `Transcript.youtube_id` is **unique** (one transcript per video)
- All SQLite anchor columns imported (including legacy roll-call booleans + `roll_call_type`)

### Slice 4b — Audit logs ✅

- Models: `FactCheckRemoval`, `SpellingCorrection` — `0010_audit_logs_and_art`
- SQLite: `fact_check_removals` (~1,122), `spelling_corrections` (~1,416)
- FKs: `transcript` via `youtube_id`; `anchor` (nullable on fact-check, required on spelling)

### Slice 4c — Art ✅

- Model: `Art` — same migration `0010`
- SQLite: `art` (~2,796 rows) including `image_data` BLOB → Postgres `BinaryField`
- FKs: `transcript_id`, `article_id`
- **Note:** import may be slow/large. Do **not** leave art as a Postgres BLOB forever — see deferred **Art / responsive images** (Gutenberg-style files + django-pictures).

---

## SQLite → Postgres: complete

All tables from `create_database.py` are now modeled in Django except the legacy SQLite `committees` table (replaced by WP taxonomy seed).

**Still deferred (schema cleanup, not missing tables):**

| Topic | Plan |
|-------|------|
| **`meeting_date`** | TextField; parse to date later |
| **Art / responsive images** | Gutenberg-style: original on disk + WebP/AVIF widths + `srcset`. **django-pictures** `PictureField` on `Art`, Caddy `/media/`, API returns srcset for Astro. Dump existing `image_data` into the field; pipeline writes files, not only BLOBs. Not a single in-BLOB WebP and not Astro `<Image>` on `/api/image/{id}`. |

**Phase 4 todo (not started):**

1. Parse `meeting_date` to a real date field
2. Art files like Gutenberg: `PictureField` + django-pictures, Caddy `/media/`, API `srcset` for Astro, backfill BLOBs, pipeline writes files

---

## Django migrations (api)

| # | File | What |
|---|------|------|
| 0001 | `initial` | Transcript, Article |
| 0002 | `reference_tables` | Journalist, Tone, Category; Article.journalist FK |
| 0003 | `rename_journalist_articles_field` | `Journalist.articles_text` |
| 0004 | `rename_category_to_articletype` | Category → ArticleType |
| 0005 | `committees` | Committee lookup table only |
| 0006 | `article_tone_and_type_fks` | Text → FK for tone + article_type |
| 0007 | `video_queue` | VideoQueue |
| 0008 | `anchors` | Anchor |
| 0009 | `anchor_transcript_youtube_id_fk` | Anchor → Transcript via `youtube_id` |
| 0010 | `audit_logs_and_art` | FactCheckRemoval, SpellingCorrection, Art |
| 0011 | `committee_to_category` | committee text → category; `committees` → `content_categories` |
| 0012 | `alter_articletype_options_and_anchor_index` | ArticleType labels; anchor index rename |
| 0015 | `article_transcript_protect` | Cannot delete a transcript while an article points at it |

---

## Import command

Default `--tables` (full import):

```text
committees,transcripts,video_queue,journalists,tones,categories,articles,anchors,fact_check_removals,spelling_corrections,art
```

Audit + art only (after anchors in Postgres):

```bash
docker compose --profile django-ninja-dev exec django-ninja-api \
  python manage.py migrate_sqlite_to_postgres \
  --sqlite-path /sqlite/fr-mirror.db \
  --tables fact_check_removals,spelling_corrections,art
```

Row strategy: preserve SQLite PKs (`update_or_create(id=...)`), idempotent re-runs, warn on missing FK targets.

---

## Commands

### Backup before import

```bash
# From droplet (see scripts/backup-fr-mirror-db.sh)
rsync fall-river-mirror:/home/ron/fall-river-mirror/app/data/fr-mirror.db ./app/data/
```

### Migrate schema + import

```bash
sudo docker compose --profile django-ninja-dev exec django-ninja-api python manage.py migrate

sudo docker compose --profile django-ninja-dev exec django-ninja-api \
  python manage.py migrate_sqlite_to_postgres --sqlite-path /sqlite/fr-mirror.db
```

Dry run:

```bash
sudo docker compose --profile django-ninja-dev exec django-ninja-api \
  python manage.py migrate_sqlite_to_postgres --sqlite-path /sqlite/fr-mirror.db --dry-run
```

### Rebuild static site (homepage content only)

Only needed when article data shown on the site changes:

```bash
./scripts/rebuild-django-static.sh
```

Pipeline/RAG tables do not require a static rebuild until exposed in API or Astro.

---

## Deferred decisions

| Topic | Plan |
|-------|------|
| **Category FK** | Done in `0013`. One desk per article/transcript. Delete → Uncategorized (not M2M). |
| **`meeting_date`** | Parse to date in a later cleanup pass |
| **Art / responsive images** | BLOBs in Postgres now. Next: `PictureField` + **django-pictures** (set `FILE_TYPES` to WebP and/or AVIF), Caddy serves `/media/`, API exposes `srcset`/`sizes`/`width`/`height` for Astro. Backfill from `image_data`; new pipeline art goes to the file field. Matches local Gutenberg (resized WebP on disk), not a CDN and not one-file WebP in the BLOB. |
| **FastAPI pipeline** | Still uses SQLite on droplet; Postgres is django-ninja only |

---

## Risks

| Risk | Mitigation |
|------|------------|
| Dates stored as TEXT in SQLite | `parse_datetime()` in import; `DateTimeField` where migrated |
| Duplicate `Transcript.youtube_id` | `0009` fails fast; dedupe before migrate |
| `art.image_data` import size/time | Run `--tables art` separately; `--skip-errors` if needed |
| Integer PKs referenced externally | Preserve IDs in import |
| Multiple articles per transcript | Slug uses `slugify(title)-{id}` |
| Two DBs | Import-only refresh — not live-synced |

---

## Related docs

- [django-ninja/README.md](../django-ninja/README.md) — run the stack, Astro SSG, live dev proxy
- [DATA_DELETION_REFERENCE.md](DATA_DELETION_REFERENCE.md) — schema relationships (SQLite-centric; partially stale)
- [create_database.py](../app/data/create_database.py) — SQLite DDL source of truth
