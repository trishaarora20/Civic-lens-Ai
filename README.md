# CivicLens AI

CivicLens AI is an intelligent civic issue reporting and prioritization platform planned for Kota, Rajasthan, India. It is an independent community project and does not submit reports to government authorities.

## Phase 1 status

The project currently provides:

- A modular Flask application factory.
- A Vercel-compatible `app` entrypoint.
- A landing page.
- A health-check endpoint.
- Baseline security headers.
- Initial pytest tests.
- Environment and development configuration.

## Phase 2 status

- Responsive CivicLens AI homepage for the Kota pilot.
- Reusable navigation and footer templates.
- Bootstrap 5 styling with local custom CSS and JavaScript.
- UI-only login and registration layouts.
- Frontend routes for `/`, `/login` and `/register`.

## Phase 3 status

- Flask-SQLAlchemy and Flask-Migrate are configured.
- Local SQLite data is stored in `instance/civiclens.db`.
- Initial `User`, `Issue`, `Vote` and `AuditLog` models are available.
- PostgreSQL/Neon connection strings are normalized for production.
- Alembic migrations manage the local and production database schema.

## Phase 4 status

- Resident registration and login are connected to the UI.
- Passwords are securely hashed and never stored as plaintext.
- Flask-Login manages logout and protected account routes.
- Public registration always creates a resident account.
- Administrator access is protected separately.
- Login and registration are CSRF protected and rate limited.

## Phase 5 status

- Residents can submit issue reports with a category, severity, location and optional coordinates and photograph.
- The public community feed shows all reports; authenticated residents have a separate My Reports page.
- Report owners can edit or delete only their own pending reports.
- Logged-in residents can comment on public reports and delete only their own comments.
- Photographs are content-validated, re-encoded and stored outside the static directory with random keys.
- Local development uses private instance storage. Production requires an injected object-storage adapter; the app does not assume a Vercel storage API.

## Map Integration - Phase A status: Complete

- Report creation and editing include an optional Leaflet location picker. Click or drag the marker to choose the civic issue location, or enter both coordinates manually; city and locality remain the text fallback.
- The picker never asks for device location, and its configured default map center is only a viewport starting point, never a submitted report coordinate.
- Coordinates are validated server-side and remain nullable for existing and new reports. Exact coordinates are not rendered on public report pages.
- `MAP_TILE_URL` and `MAP_TILE_ATTRIBUTION` configure the tile layer and its visible attribution. `MAP_DEFAULT_LATITUDE`, `MAP_DEFAULT_LONGITUDE` and `MAP_DEFAULT_ZOOM` configure only the initial viewport. The defaults are shown in `.env.example`.
- The default uses OpenStreetMap's public tile endpoint. Review the current tile provider usage policy and choose an appropriate provider for production traffic; the app does not assume a paid or Vercel-specific map API.
- Phase A added the location foundation; Phase B provides a privacy-rounded Community Map and a protected Officer Map with category, severity, status and locality filters. Map intelligence remains future work.

## Phase B: Role-based portals and access control

- One shared authentication system serves Community Member, Officer and Admin accounts through separate portal experiences. The landing page and public navigation link to Community login/registration, Officer login/access requests, and Admin login; the initial Admin setup link appears only when no Admin exists and `ADMIN_SETUP_SECRET` is configured. Community sign-in and registration are at `/community/login` and `/community/register`; officer sign-in and access requests are at `/officer/login` and `/officer/register`; administrator sign-in is `/admin/login`. `/login` and `/register` remain community-only aliases.
- Each login route accepts only its own database role. Public community registration always creates a Community Member (`resident`) account; Officer and Admin roles cannot be self-assigned.
- Officer registration creates a pending access request, not an active account. Applicants provide their department, designation and reason. Requests are reviewed internally by CivicLens administrators; they are not sent to government departments or municipal corporations.
- Community members land on their dashboard, can submit reports and comments, and can browse the public feed and the community map. Map markers are rounded to three decimal places and omit account details.
- Approved officers land at `/officer/dashboard` (the legacy `/officer` URL remains available) and use a distinct, protected review dashboard with total and per-status report counts, a report table, report review pages and an advanced filtered Officer Map. They can record status changes and required public remarks; changes are persisted and appear in report details.
- Administrators use the protected Admin Dashboard to review requests and their pending/approved/rejected counts, review Community reports and mapped locations from the shared database, manage officer accounts, and review audit logs. Approving an applicant creates an inactive account and a single-use activation link that expires after 24 hours. The officer chooses a password through that link; no passwords are emailed or stored in plaintext. Approvals and rejections record the deciding administrator and timestamp in the audit history; rejection requires a reason.
- Create the initial administrator either through the protected `create-admin` Flask CLI command or the one-time `/admin/setup` page. The CLI asks for the admin name and email and prompts for a hidden, confirmed password. The web setup page additionally requires `ADMIN_SETUP_SECRET`. Both refuse to create another administrator or reuse an existing account email. `provision-admin` remains as a CLI alias. A separate `create-test-officer` CLI command is available only in local development and prompts for credentials; it has no default password and refuses production/testing configurations.
- Role checks run on the backend. Deactivated users lose authenticated access on their next request. Officer account changes and report workflow updates are audit logged.
- Every page uses the shared footer with the exact credit `Made by Trisha Arora` and the line `© 2026 CivicLens AI. All rights reserved.`
- CivicLens AI remains an independent reporting platform; it does not submit reports to municipal authorities.

### Run and test the portals locally

```powershell
python -m flask --app app db upgrade
python -m flask --app app create-admin
python -m flask --app app run --debug --host 127.0.0.1 --port 5000
```

Run these commands from the project directory. The first command applies migrations without deleting or resetting existing accounts, reports, comments or requests. `create-admin` interactively asks for the admin email and name, then asks for a hidden password twice. Run it only for the first administrator; it refuses to create another. Start the server after provisioning.

Sign in at `http://127.0.0.1:5000/admin/login`. The **Officer Access Requests** section on the Admin Dashboard shows each applicant's name, email, department, designation, reason, request date and status, along with pending, approved and rejected counts. Approve an eligible request or provide a reason to reject it. The administrator's identity and decision time are audit logged.

#### One-time Admin setup page (alternative)

To enable the first-Admin page for local setup, generate a unique secret and put it in `.env` as `ADMIN_SETUP_SECRET` (do not commit or log it). For example, generate a value with Python:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

With the app running, open `http://127.0.0.1:5000/admin/setup`, then enter the secret, Admin name, email and a strong password. The page is CSRF-protected and rate-limited. After successful creation it is permanently unavailable while an administrator exists; remove `ADMIN_SETUP_SECRET` from the environment after setup. Admin login is at `/admin/login`. The Admin Dashboard displays real Community reports, available report locations on the map, Officer access requests, and active Officer accounts. Continue to use the existing Community and Officer portals; all three use the same database.

If this database has more than one administrator already, resolve that existing account state before applying the migration that enforces a single administrator. No user or report rows are deleted by the migration.

To test the complete approval and activation workflow locally without configuring email:

1. Open `http://127.0.0.1:5000/officer/register`.
2. Submit the applicant name, email, department, designation and access reason. The request remains pending and cannot sign in.
3. Sign in as the administrator at `http://127.0.0.1:5000/admin/login`.
4. Approve the request in **Officer Access Requests**. In local development, the Admin Dashboard displays a one-time activation link for that applicant. Share it directly and securely with the applicant; it expires after 24 hours. The dashboard can issue a replacement link if needed. With SMTP configured, the link is sent to the applicant instead.
5. The applicant opens the activation link, chooses a password, and then signs in at `http://127.0.0.1:5000/officer/login`. Only after password setup is complete does the account become active and gain access to `/officer/dashboard`.
6. Open a report, add an official status update and verify that its status and remark appear on the public report detail page.

For production approvals, configure the existing SMTP settings (`SMTP_HOST`, `SMTP_FROM`, and any required SMTP authentication/TLS options) before approving requests. Approval is blocked in production when SMTP delivery is not configured. Local-development fallback links are displayed only to the authenticated administrator and are never written to application logs.

For quick local testing without submitting a request or using the Admin UI, run the development-only command:

```powershell
python -m flask --app app create-test-officer --email officer@example.com --first-name Test --last-name Officer --department-area "Roads, Talwandi"
```

It prompts for a temporary password without putting it in shell history, works only in local development, and has no default credentials. Sign in at `http://127.0.0.1:5000/officer/login`; the test officer must replace the temporary password before reaching the dashboard. Community accounts can be created at `http://127.0.0.1:5000/community/register` and sign in at `http://127.0.0.1:5000/community/login`.

Run the complete test suite with:

```powershell
python -m pytest -q
```

## Technology plan

- Backend: Python and Flask
- Database: SQLite locally, PostgreSQL in production
- Frontend: HTML, CSS, JavaScript and Jinja2
- Maps: Leaflet.js and OpenStreetMap
- AI: Gemini API
- Duplicate detection: Scikit-learn
- Hosting: Vercel
- Image storage: provider-backed object storage through the application adapter

## Prerequisites

- Python 3.12 or newer
- Git
- A virtual environment tool included with Python

## Setup

Run these commands from the project folder:

```powershell
python -m venv .venv
.\\.venv\\Scripts\\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Edit `.env` and set a unique `SECRET_KEY`.

### Test password-reset email with Mailtrap

1. In Mailtrap, open **Email Testing**, select an inbox, then open its **SMTP
   Settings** (the exact menu label can vary).
2. Copy the sandbox's host, port, username and password into
   `MAILTRAP_SMTP_HOST`, `MAILTRAP_SMTP_PORT`, `MAILTRAP_SMTP_USERNAME`, and
   `MAILTRAP_SMTP_PASSWORD` in `.env`. Do not use invented or production SMTP
   values; use the values shown for your inbox.
3. Set `MAILTRAP_SMTP_FROM` to a sender address accepted by the sandbox.
   Configure `MAILTRAP_SMTP_USE_TLS` / `MAILTRAP_SMTP_USE_SSL` to match the
   transport shown in the inbox settings (enable only the indicated mode).
4. For local testing, keep `PUBLIC_BASE_URL=http://127.0.0.1:5000` and run:

   ```powershell
   python -m flask --app app run --debug --host 127.0.0.1 --port 5000
   ```

5. Visit `http://127.0.0.1:5000/forgot-password`, submit a registered email,
   then inspect the Mailtrap inbox and open the reset link in the same browser.

The app also accepts generic `SMTP_*` names, but the `MAILTRAP_SMTP_*` variables
take precedence. Mailtrap Email Testing captures messages in its sandbox; it
does not deliver them to the resident's real inbox. Never commit `.env` or
SMTP credentials.

For production, set `PUBLIC_BASE_URL` to the HTTPS deployment URL. Vercel can
fall back to its generated `VERCEL_URL` when `PUBLIC_BASE_URL` is unset.

## Run

```powershell
python -m flask --app app db upgrade
python -m flask --app app run --debug
```

Open `http://127.0.0.1:5000` and check `http://127.0.0.1:5000/health`.
Use **Public reports** to browse reports; sign in to access **My reports**, submit an issue, or comment.
Set the optional map settings in `.env` to use a different XYZ tile URL and its required attribution.
Local photographs are stored under `instance/issue-images/`; do not serve that
directory directly or use it for production persistence.

For production, configure `ISSUE_IMAGE_STORAGE` with an adapter implementing
`save(key, content)`, `read(key)` and `delete(key)`, backed by the chosen
provider's supported SDK and credentials. The app supplies a random key made
of 32 lowercase hexadecimal characters and a validated `.jpg`, `.png` or
`.webp` suffix. Configure the provider's bucket and
access policy so access is mediated through the app; do not put credentials in
browser code or expose private storage paths. `ISSUE_IMAGE_STORAGE` is a Flask
configuration object, not an environment variable; a provider adapter must be
selected and initialized in the server application using provider-documented
settings. No provider API is built into this phase.

## Test

```powershell
.\.venv\Scripts\python.exe -m pytest
```

On macOS/Linux, use `.venv/bin/python -m pytest` instead.

## Vercel entrypoint

Vercel loads the top-level `app` variable from `app.py`. The project declares Python 3.12+ in `pyproject.toml` and `.python-version`. Further dashboard and deployment features will be expanded in later phases; persistent data and uploads must not use local storage in production.

## Security

Do not commit `.env` or real secrets. See [SECURITY.md](SECURITY.md) for the active checklist.
Password-reset links use a random single-use token; only its SHA-256 hash is
stored, and it expires after 30 minutes. The token is in the URL fragment and
is submitted in the CSRF-protected form, not the HTTP request URL. The email
delivery response does not reveal whether an account exists.
