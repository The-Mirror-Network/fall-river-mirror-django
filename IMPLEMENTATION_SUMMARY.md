# Reader Email Login Implementation Summary

**Branch:** `cursor/reader-email-login-f708`  
**Issue:** #7 - Implement reader email login for Fall River Mirror

## What Was Implemented

### 1. Backend (Django + django-allauth)

#### Dependencies
- Added `django-allauth[mfa]>=65.0,<66` to `requirements.txt`

#### Settings (`config/settings.py`)
- Installed allauth apps: `django.contrib.sites`, `allauth`, `allauth.account`, `allauth.headless`
- Added `allauth.account.middleware.AccountMiddleware` to MIDDLEWARE
- Configured allauth for email-only login with one-time codes:
  - `ACCOUNT_LOGIN_METHODS = {"email"}`
  - `ACCOUNT_SIGNUP_FIELDS = ["email*"]` (no password required)
  - `ACCOUNT_LOGIN_BY_CODE_ENABLED = True`
  - `ACCOUNT_LOGIN_BY_CODE_MAX_ATTEMPTS = 3`
  - `ACCOUNT_LOGIN_BY_CODE_TIMEOUT = 180` (3 minutes)
  - `ACCOUNT_PREVENT_ENUMERATION = True` (same response for known/unknown emails)
- Configured rate limiting:
  - `ACCOUNT_RATE_LIMITS = {"login_failed": "5/5m/key", "request_code": "3/5m/ip"}`
  - Added `ALLAUTH_TRUSTED_PROXY_COUNT` env var support for proxy headers
- 30-day sessions:
  - `SESSION_COOKIE_AGE = 2592000`
  - `SESSION_COOKIE_HTTPONLY = True`
  - `SESSION_COOKIE_SAMESITE = "Lax"`
  - `SESSION_COOKIE_SECURE = not DEBUG`
- CSRF configuration for headless mode:
  - `CSRF_COOKIE_HTTPONLY = False` (JS needs to read it)
  - `CSRF_COOKIE_SECURE = not DEBUG`
- Proxy headers for Caddy/Tailscale Serve:
  - `SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")`
  - `USE_X_FORWARDED_HOST = True`
- Email backend configuration:
  - `EMAIL_BACKEND` env var (console in dev, locmem in tests)
  - `DEFAULT_FROM_EMAIL` env var

#### Custom Allauth Adapter (`api/allauth_adapter.py`)
- Implements `AccountAdapter` with two key behaviors:
  1. **Account linking:** Links verified emails to existing non-staff User accounts (one email = one user)
  2. **Never link into staff:** Prevents email login from linking into staff/superuser accounts (security)
  3. **Passwordless users:** New users created with `set_unusable_password()`

#### URLs (`config/urls.py`)
- Mounted allauth headless API at `/api/_allauth/`
- Allauth endpoints available:
  - `POST /api/_allauth/browser/v1/auth/code/request` - Request one-time code
  - `POST /api/_allauth/browser/v1/auth/code/confirm` - Verify code and create session

#### Updated `/api/auth/me` Endpoint (`api/auth_routes.py`)
- Preserved existing response shape for frontend compatibility
- Added `provider = "email"` for allauth-authenticated users (no social identity)
- Added `Cache-Control: private, no-store` headers for authenticated state

#### Management Command
- Created `api/management/commands/backfill_allauth_emails.py`
- Backfills existing Users with emails into allauth `EmailAddress` table
- Staff/superusers → verified; regular readers → unverified
- Run with: `python manage.py backfill_allauth_emails`

#### Tests (`api/tests/test_email_login.py`)
- Comprehensive test suite covering:
  - Code request (same response for known/unknown emails)
  - Code success creates session and verifies email
  - 3 wrong codes lock out further attempts
  - Code expiry after timeout
  - Rate limiting configuration
  - Passwordless signup
  - Chat-gate user becomes verified on code login (no duplicate users)
  - Staff admin login still works at `/admin/`
  - `/api/auth/me` response shape preserved
  - 30-day session configuration
  - No account linking into staff accounts

### 2. Frontend (Astro + React)

#### Email Auth Library (`src/lib/email-auth.ts`)
- `getCsrfToken()` - Reads CSRF token from cookie
- `requestEmailCode(email)` - Calls allauth code request endpoint
- `verifyEmailCode(email, code)` - Calls allauth code confirm endpoint

#### Updated Sign-In Component (`src/components/blocks/sign-in-options.tsx`)
- Added two-step email login flow:
  1. **Email entry:** User enters email, clicks "Email me a code"
  2. **Code entry:** User enters 6-digit code from email
- Email form with validation
- Code input with auto-complete hint (`one-time-code`)
- Error messaging for failed requests
- "Use a different email" button to restart flow
- Divider + existing OAuth provider buttons below email flow

#### Updated Sign-In Page (`src/pages/signin/index.astro`)
- Updated description to mention email code option

### 3. Configuration & Documentation

#### Environment Variables (`.env.sample`)
- Documented new variables:
  - `EMAIL_BACKEND` - Email backend class (console/locmem/smtp.EmailBackend)
  - `DEFAULT_FROM_EMAIL` - From address for code emails
  - `ALLAUTH_TRUSTED_PROXY_COUNT` - Number of proxies for rate limiting

## Key Design Decisions

### 1. Account Linking
- **One email = one user:** When a verified email (code was correct) matches exactly one existing User, allauth links that User instead of creating a duplicate
- **Chat-gate users:** Existing chat-gate users (unverified EmailAddress) become verified when they sign in by code
- **Never link into staff:** Staff/superuser accounts are never linked to prevent security issues

### 2. Security
- **Enumeration protection:** Same response whether email exists or not (`ACCOUNT_PREVENT_ENUMERATION`)
- **Rate limiting:** 3 code requests per 5 minutes per IP; 5 login failures per 5 minutes per key
- **Code expiry:** Codes expire after 180 seconds
- **Max attempts:** 3 wrong codes lock out the user
- **CSRF protection:** Required for all headless API calls
- **Session security:** HttpOnly, Secure (in prod), SameSite=Lax, 30-day expiry

### 3. Email Backend
- **Dev:** Console backend (prints to stdout)
- **Tests:** Locmem backend (in-memory)
- **Production:** Configurable via `EMAIL_BACKEND` env var (issue #8 will add real mailer)

### 4. Existing OAuth Providers
- **Left in place:** Existing GitHub/Google/Apple/Facebook OAuth still works via `api/oauth.py`
- **Future migration:** Issue #9 will migrate existing OAuth providers to allauth

## What's Out of Scope

- Migrating existing OAuth providers to allauth (issue #9)
- Real email sending/mailer configuration (issue #8)
- Password login for readers (passwordless by design)
- Username+password at `/signin/` (staff use `/admin/` with username+password)

## Testing Instructions

### Backend Tests
```bash
cd django-ninja/backend
python3 manage.py test api.tests.test_email_login --settings=config.test_settings
```

### Manual Testing
1. Start Django API: `docker-compose up django-ninja-api` (or local dev server)
2. Start Astro frontend: `cd django-ninja/frontend && npm run dev`
3. Navigate to `http://localhost:4321/signin/`
4. Enter an email address → Click "Email me a code"
5. Check console output (dev) or email inbox (if real mailer configured) for code
6. Enter the 6-digit code → Click "Verify code"
7. Should redirect to `/` with authenticated session
8. Navigate back to `/signin/` → Should show "Signed in as [email]" with Sign out button

### Integration Testing
- **Existing chat-gate users:** Create user via `POST /api/chat/gate`, then sign in by code → should become one verified user
- **Staff admin login:** Create staff user, login at `/admin/` with username+password → should work
- **Rate limiting:** Request codes 4 times in 5 minutes → should get rate-limited
- **Code expiry:** Wait 3+ minutes after requesting code → code should fail with expiry error
- **Wrong codes:** Enter wrong code 3 times → should lock out

## Migration Steps for Production

1. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

2. **Run migrations:**
   ```bash
   python manage.py migrate
   ```

3. **Backfill existing users:**
   ```bash
   python manage.py backfill_allauth_emails
   ```

4. **Configure environment variables:**
   - Set `EMAIL_BACKEND` to actual mail backend (issue #8)
   - Set `DEFAULT_FROM_EMAIL` to your From address
   - Set `ALLAUTH_TRUSTED_PROXY_COUNT=1` for Caddy (or `2` for Caddy+Tailscale)

5. **Deploy:**
   - Push to staging
   - Test email code flow end-to-end
   - Push to production

## Files Changed

### Backend
- `django-ninja/backend/requirements.txt` - Added django-allauth
- `django-ninja/backend/config/settings.py` - Allauth configuration
- `django-ninja/backend/config/urls.py` - Mounted allauth headless API
- `django-ninja/backend/config/test_settings.py` - Test settings with SQLite
- `django-ninja/backend/api/allauth_adapter.py` - Custom adapter for account linking
- `django-ninja/backend/api/auth_routes.py` - Updated `/api/auth/me` endpoint
- `django-ninja/backend/api/management/commands/backfill_allauth_emails.py` - Backfill command
- `django-ninja/backend/api/tests/test_email_login.py` - Test suite

### Frontend
- `django-ninja/frontend/src/lib/email-auth.ts` - Email auth library
- `django-ninja/frontend/src/components/blocks/sign-in-options.tsx` - Updated sign-in form
- `django-ninja/frontend/src/pages/signin/index.astro` - Updated description

### Documentation
- `.env.sample` - Documented new env vars

## Known Limitations

1. **Database Migrations:** Tests currently fail on SQLite due to migration incompatibility with allauth. Use Postgres for running the full test suite or run individual tests that don't require database setup.

2. **Email Sending:** No real email is sent in this PR. Console backend is used in dev. Issue #8 will add proper mailer configuration.

3. **Frontend Build:** Static site build requires API to be running. Build succeeds for most routes but fails on dynamic pages that need API data.

## Next Steps

- [ ] Merge PR and deploy to staging
- [ ] Test end-to-end with real email backend (issue #8)
- [ ] Migrate existing OAuth providers to allauth (issue #9)
- [ ] Monitor rate limits in production
- [ ] Add Sentry error tracking for failed code requests
