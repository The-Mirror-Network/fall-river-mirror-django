# HTTP API architecture

Public HTTP is Django Ninja at `/api/` (host `:8005`). Pipeline handlers live in
[`django-ninja/backend/app/routers/`](../django-ninja/backend/app/routers/); Django Ninja mounts them from
[`api/ops/`](../django-ninja/backend/api/ops/).

For the full narrative (diagram, router table, testing notes), see [**Application architecture**](../README.md#application-architecture) in the README.

## Summary

| Layer | Location | Role |
|-------|----------|------|
| App factory | [`app/main.py`](../django-ninja/backend/app/main.py) | Leftover FastAPI wiring |
| Dependencies | [`app/dependencies.py`](../django-ninja/backend/app/dependencies.py) | `AppDependencies` |
| Routes | [`app/routers/`](../django-ninja/backend/app/routers/) | Domain handlers (Ninja ops call these) |
| Orchestration | [`app/services/`](../django-ninja/backend/app/services/) | `PipelineService`, `ImageService` |

## Routers

| Module | Purpose |
|--------|---------|
| `health.py` | Health check |
| `transcripts.py` | Transcript CRUD/fetch/list/pending |
| `articles.py` | Articles, generation, bullet points |
| `images.py` | Art/image endpoints |
| `queue.py` | Video queue maintenance |
| `pipeline.py` | `POST /pipeline/run` |
| `wordpress.py` | WordPress sync and repair helpers |
| `journalist.py` | Journalist metadata |
| `crawler.py` | YouTube crawler |
| `editor.py` | Spell-check, fact-check, related tooling |

## Testing

[`tests/conftest.py`](../tests/conftest.py) overrides **`AppDependencies`** so routes receive an in-memory DB and mocks.

## Historical note

Earlier drafts of this document tracked a **planned** split of `main.py` into routers. That split is **implemented**; use this file and the README section above as the source of truth.
