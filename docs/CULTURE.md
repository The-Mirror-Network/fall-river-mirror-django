# Culture (People)

The Culture section lives in the Django `culture` app. v1 is **People**: Fall River famous figures and influencers (5,000+ followers on a platform, with an admin override).

## Add a person

1. Open Django admin → **Culture → People**.
2. Fill Basics, Fall River connection, optional photo (JPEG/PNG/WebP ≤ 5 MB), and social accounts inline.
3. Leave **Published** unchecked until ready. Influencers need ≥ 5,000 followers on one account, or tick **Allow under threshold** and add an override reason.
4. After publishing, rebuild the static site so `/culture/` and profile pages update:

```bash
./scripts/rebuild-django-static.sh
```

## Seed the starter batch

Seventeen unpublished drafts (14 famous, 3 influencers). Dry-run by default:

```bash
cd django-ninja/backend
python manage.py seed_culture_people
python manage.py seed_culture_people --apply
```

`--refresh-drafts` updates fields only on rows that are still unpublished. Published people and Ronald’s edits are never overwritten on a normal re-run.

## API

- `GET /api/culture/people` — published list (`?category=famous|influencer`)
- `GET /api/culture/people/{slug}` — public profile + social accounts
- `GET /api/culture/people/{slug}/photo` — public photo bytes
- `GET /api/culture/admin/people/{id}/photo` — staff preview (drafts allowed)

## Migrate

```bash
python manage.py migrate culture
```
