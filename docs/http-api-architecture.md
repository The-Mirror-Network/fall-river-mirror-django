# HTTP API architecture

Public HTTP is Django Ninja at `/api/` (host `:8005`). Pipeline handlers live in
[`django-ninja/backend/api/routes/`](../django-ninja/backend/api/routes/); Django Ninja mounts them from
[`api/ops/`](../django-ninja/backend/api/ops/). Services are built in [`app/runtime.py`](../django-ninja/backend/app/runtime.py).

For the full narrative (diagram, router table, testing notes), see [**Application architecture**](../README.md#application-architecture) in the README.

## Summary

| Layer | Location | Role |
|-------|----------|------|
| Dependencies | [`app/dependencies.py`](../django-ninja/backend/app/dependencies.py) | `AppDependencies` |
| Routes | [`api/routes/`](../django-ninja/backend/api/routes/) | Domain handlers (Ninja ops call these) |
| Orchestration | [`app/services/`](../django-ninja/backend/app/services/) | `PipelineService`, `ImageService` |

## Routers

| Module | Purpose |
|--------|---------|
| `transcripts.py` | Transcript CRUD/fetch/list/pending |
| `articles.py` | Articles, generation, bullet points |
| `images.py` | Art/image endpoints |
| `queue.py` | Video queue maintenance |
| `pipeline.py` | `POST /pipeline/run` |
| `journalist.py` | Journalist metadata |
| `crawler.py` | YouTube crawler |
| `editor.py` | Spell-check, fact-check, related tooling |

## Testing

[`tests/conftest.py`](../tests/conftest.py) patches the Django Ninja dependency lookup so routes receive an in-memory DB and mocks.

## Historical note

Earlier drafts of this document tracked a **planned** split of `main.py` into routers. That split is **implemented**; use this file and the README section above as the source of truth.
