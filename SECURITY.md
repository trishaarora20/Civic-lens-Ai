# CivicLens AI Security Checklist

## Phase 1 protections

- [x] Secrets are loaded from environment variables.
- [x] `.env` is excluded from Git.
- [x] Development secret values are not used as production secrets.
- [x] Production cookies are configured for Secure, HttpOnly and SameSite=Lax.
- [x] Baseline CSP, frame, content-type and referrer headers are added.
- [x] HSTS is enabled in production mode.
- [x] No passwords, API keys or private sessions are stored or logged.

## Authentication and authorization

- [x] Flask-WTF CSRF protection is enabled for state-changing requests.
- [x] Passwords use Werkzeug secure password hashing.
- [x] Password reset tokens are random, single-use, time-limited, and stored only as SHA-256 hashes.
- [x] Reset tokens are delivered in the URL fragment and removed from browser history after capture, keeping them out of HTTP request paths.
- [x] Password reset requests use a generic response and are rate limited.
- [x] Reset email uses configurable SMTP settings and does not include credentials in code.
- [x] Mailtrap sandbox credentials are read from `.env` using `MAILTRAP_SMTP_*` variables (generic `SMTP_*` aliases also work).
- [x] `.env` is ignored by Git; `.env.example` contains placeholders only.
- [x] Password reset delivery failures are logged without including addresses, tokens, or credentials.
- [x] Password reset enforces password strength and confirms the new password.
- [x] Login, registration and reset password inputs provide accessible show/hide controls.
- [x] Community member (`resident`), officer and administrator roles are enforced server-side by role-specific route guards.
- [x] Community, Officer and Admin login routes accept only their corresponding database role; public registration always assigns `resident`.
- [x] Community and Officer sign-in have separate URLs, page designs and navigation. Public officer registration creates a pending access request, never an active account.
- [x] Application routes allow only administrators to approve/reject officer requests or create/manage officer accounts; public forms cannot assign officer/admin roles.
- [x] Officer request submission, approval and rejection are CSRF protected and rate limited. Rejections require a reason, and decisions are audit logged.
- [x] Applicant passwords are securely hashed. Pending applicants have no User account or authenticated access; request password hashes are cleared after approval or rejection. The local workflow does not require email delivery.
- [x] Admin-provisioned officers have an assigned department/area, explicit active status and temporary password; forced password change gates authenticated access until the password is changed.
- [x] Officers approved from a request use the password they selected; only admin-provisioned and local test accounts require temporary-password rotation.
- [x] The local `create-test-officer` CLI prompts for a password, refuses production/testing configurations and does not provide hardcoded credentials.
- [x] Administrators are provisioned through the protected CLI command, not public registration or the officer-management form.
- [x] Deactivated accounts are not loaded into authenticated sessions on subsequent requests.
- [x] Administrative routes require the administrator role and officer workflows require the officer role.
- [x] Administrator accounts are provisioned through a protected CLI command.
- [x] Unauthorized resident access and CSRF rejection are covered by tests.
- [x] Report edits/deletes and comment deletions verify authenticated ownership on the server.
- [x] Comment creation/deletion use POST, CSRF protection and rate limits.
- [x] Comment text is required, length-limited and rendered with template autoescaping.
- [x] Official report updates require a status and explanation, are shown in the public report history, and are protected by CSRF and officer authorization.
- [x] Officer account changes and officer report status/progress actions are written to the administrator-only audit log.
- [x] The advanced Officer Map requires officer authorization and provides category, severity, status and locality filters; public community coordinates remain rounded.
- [ ] Configure a shared production rate-limit storage backend before high-volume deployment.

## Input and database security

- [x] Use SQLAlchemy ORM and a migration for the issue image storage key.
- [x] Validate required report fields, categories, severities, coordinate ranges, precision, paired presence and input lengths server-side.
- [x] Keep latitude and longitude nullable; existing reports without coordinates remain valid and are preserved by the migration chain.
- [x] Do not render exact coordinates on public report details; collect only an explicitly selected civic-issue location, never device location.
- [x] The authenticated Community Map rounds report coordinates to three decimal places and excludes reporter identity and email from map data.
- [x] Exact report coordinates are available to authorized officers in the role-protected Officer Map and to a resident on their own report form; public community map coordinates remain rounded.
- [x] Disable browser geolocation with Permissions-Policy and do not call the geolocation API from the picker.
- [x] Restrict external map images to the configured tile origin and Leaflet asset host in CSP; require HTTPS tile URLs in production.
- [x] Display the configured tile attribution and review the selected provider's usage policy before deployment.
- [ ] Before building public map endpoints, define how private or residential issue locations will be excluded or generalized.
- [x] Use parameterized queries only.
- [x] Use database transactions for report creation, edits and deletion.

## Upload security

- [x] Accept only decoded JPEG, PNG and WebP images, with a 5 MiB upload limit and pixel-count limit.
- [x] Validate actual image content, then re-encode images to remove embedded metadata.
- [x] Use random storage keys and never accept a storage path from the browser.
- [x] Keep local development images outside the static directory and expose them only through an application route.
- [x] Require an injected production image-storage adapter; production uploads never fall back to local disk.
- [x] Keep reporter identity private on public report pages.
- [x] Show only account display names in the public feed and comments; never render email addresses or credentials.
- [x] Restrict My Reports queries to the authenticated user's ID.
- [ ] Select and configure a production object-storage provider and adapter using that provider's supported documentation.

## API and AI security

- [ ] Store Gemini credentials in environment variables.
- [ ] Never expose API secrets to browser JavaScript.
- [ ] Validate AI response structure.
- [ ] Implement manual fallbacks.
- [ ] Rate-limit AI calls.

## Operations and privacy

- [ ] Add appropriate rate limits.
- [ ] Log administrator actions without sensitive values.
- [ ] Avoid public display of private user information.
- [ ] Provide privacy and account deletion information.
- [ ] Hide stack traces in production.
- [ ] Review dependency and upload limits before deployment.
