# Manual Verification for Image Cache Headers (PR #28)

## Quick Test Commands

### 1. Check cache headers on staging
```bash
# Replace with actual staging URL
curl -I https://your-staging-domain.ts.net/api/image/1
```

Expected output:
```
HTTP/1.1 200 OK
Content-Type: image/png
Cache-Control: public, max-age=2592000, immutable
Last-Modified: Wed, 25 Nov 2026 19:45:00 GMT
```

### 2. Verify 404 responses don't get long cache
```bash
curl -I https://your-staging-domain.ts.net/api/image/99999
```

Expected: No `Cache-Control` header or short-lived cache (not `immutable`).

### 3. Test with dev override (IMAGE_CACHE_MAX_AGE=0)
```bash
# In .env or docker-compose environment
IMAGE_CACHE_MAX_AGE=0

# Restart Django API
docker compose --profile django-ninja-dev restart django-ninja-api

# Check headers
curl -I http://localhost:8005/api/image/1
```

Expected:
```
Cache-Control: public, max-age=0, must-revalidate
```

### 4. Run Django tests
```bash
cd django-ninja/backend
python manage.py test api.tests.test_image_cache --settings=config.settings
```

Expected: All 7 tests pass.

### 5. Lighthouse audit
1. Open staging homepage in Chrome
2. DevTools > Lighthouse
3. Run Performance audit
4. Check "Serve static assets with an efficient cache policy"
5. Verify images under `/api/image/` show 30-day cache

## Expected Improvements

**Before:** Lighthouse flags short cache TTL  
**After:** Images cacheable for 30 days, Lighthouse warning resolved

## Technical Details

- **Layer:** Django Ninja API endpoint (`/api/image/{art_id}`)
- **Storage:** Postgres BinaryField (`art.image_data`)
- **Proxy:** Caddy forwards `/api/*` to `django-ninja-api:8000`
- **Headers added:** Cache-Control, Last-Modified
- **Immutable safe:** Art IDs never reused; regeneration creates new ID

## Files Modified

- `django-ninja/backend/api/router.py` — Added cache headers
- `django-ninja/backend/config/settings.py` — Added IMAGE_CACHE_MAX_AGE setting
- `.env.sample` — Documented new setting
- `django-ninja/backend/api/tests/test_image_cache.py` — Test suite

## Related

- Issue: #10
- PR: #28
- Branch: `cursor/image-cache-headers-9d67`
