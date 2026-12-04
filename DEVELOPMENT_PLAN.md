# CivicLens AI Development Plan

## Goal

Build a secure, responsive civic issue reporting platform in small, reviewable phases.

## Phase 1: Project architecture and environment setup

- Create a modular Flask project structure.
- Export a Vercel-compatible `app` object.
- Add environment and Python configuration.
- Add a health endpoint and baseline security headers.
- Add initial pytest coverage.

## Phase 2: Flask application and frontend foundation - Complete

- Add base templates and a professional responsive design.
- Introduce route blueprints. **Complete**
- Improve error pages and navigation. **Complete**
- Create the responsive Kota pilot homepage. **Complete**
- Create UI-only login and registration pages. **Complete**
- Add Bootstrap 5 and reusable Jinja2 components. **Complete**
- Verification: 5 pytest tests pass; homepage, login, registration and static assets return HTTP 200. **Complete**

## Phase 3: Database models and migrations - Complete

- Configure Flask-SQLAlchemy.
- Add SQLAlchemy models. **Complete**
- Initialize Flask-Migrate and create migrations. **Complete**
- Add SQLite local and PostgreSQL production configuration. **Complete**
- Add initial User, Issue, Vote and AuditLog models with relationships, constraints and indexes. **Complete**
- Apply migration `a6d3116698a7` locally. **Complete**
- Verification: 8 pytest tests pass, including model relationships and vote uniqueness. **Complete**

## Phase 4: Secure authentication and authorization - Complete

- Implement registration, login, logout and protected account access. **Complete**
- Add Werkzeug password hashing and password hash migration. **Complete**
- Add Flask-Login session handling and resident/administrator role checks. **Complete**
- Add Flask-WTF CSRF protection and server-side input validation. **Complete**
- Add login and registration rate limits. **Complete**
- Add a CLI-only first-administrator provisioning process. **Complete**
- Verification: 15 pytest tests pass, covering authentication, password hashing, roles, CSRF and unauthorized access. **Complete**

## Phase 5: Issue reporting and photograph storage - Complete

- [x] Add resident issue submission with validated category, severity, location and optional coordinates.
- [x] Provide an ordered public community feed, report detail pages and a private My Reports view.
- [x] Restrict editing and deletion to the authenticated owner while a report is pending.
- [x] Validate JPEG, PNG and WebP content and size; store random object keys instead of filesystem paths.
- [x] Use private local storage only for development and a storage adapter boundary for production object storage.
- [x] Add public report comments with authenticated, CSRF-protected submission and owner-only deletion.
- [x] Add a comments migration; deleting a report cascades its comments, consistent with related issue data.
- [x] Document production adapter requirements without assuming a Vercel-specific storage API.
- [x] Verify migrations, persistence, authentication restart flow, issue ownership and image/comment validation.

## Map Integration - Phase A: Location foundation - Complete

- [x] Keep issue coordinates optional and nullable; existing coordinate-free reports remain valid.
- [x] Add a Leaflet picker to report creation and editing with click-to-place, draggable marker and clear controls.
- [x] Keep locality and manual coordinate entry as fallbacks; validate coordinate ranges, precision and coordinate pairs on the server.
- [x] Configure the HTTPS tile URL and attribution through environment settings, with a matching image-source CSP rule.
- [x] Never request device location; do not show exact coordinates on public report pages.
- [x] Verify selected, invalid and missing coordinates, access control, and preservation of existing reports during migrations.

## Phase B: Role-based portals and access control - Complete

- [x] Provide distinct Community, Officer and Admin sign-in entry points backed by the shared authentication system; each entry accepts only its database role.
- [x] Keep community registration resident-only and provide separate Community Login/Registration URLs.
- [x] Provide `/officer/register` as a pending access-request workflow; administrators approve or reject requests before Officer accounts are created.
- [x] Store applicant passwords as hashes, clear the request hash after a decision, and support local approval without requiring email delivery.
- [x] Enforce backend role checks and provide separate Community, Officer and Admin navigation and dashboard experiences.
- [x] Let administrators provision officers with department/area, account status and a temporary password; require password rotation at first sign-in and audit account changes.
- [x] Provide a development-only prompted CLI command for creating test officers without a hardcoded password.
- [x] Provide the `/officer/dashboard` review dashboard with total/status metrics, report metadata and View/Review actions while retaining `/officer` compatibility.
- [x] Provide a protected Officer Map with category, severity, status and locality filters, while keeping community map coordinates privacy-rounded.
- [x] Add protected officer report review, rejection reasons, official progress history and community-visible status updates.
- [x] Add the shared exact footer credit `Made by Trisha Arora` and `© 2026 CivicLens AI. All rights reserved.` to all pages.
- [x] Preserve reports, comments, votes, image uploads and location-picker data through migrations; test cross-portal access and migrations.

## Phase 6: Issue dashboard and status management

- Expand the role dashboards with additional resident filters and reporting tools.

## Phase 7: Community Map expansion - Future

- Add category/status filters, locality search and a map/list toggle to the current privacy-rounded Community Member Map.
- Consider fuller map cards and marker clustering after the privacy and tile-provider behavior is reviewed.

## Future: Map intelligence (separate phase)

- Consider clustering, heatmaps, nearby issue discovery, locality analytics, duplicate suggestions and advisory AI.
- Do not infer analytics or AI features from map coordinates until their privacy, quality and authorization requirements are designed.

## Phase 8: Gemini AI integration

- Add image analysis and report suggestion services.
- Keep predictions advisory and handle service failures safely.

## Phase 9: Duplicate detection

- Implement text preprocessing, TF-IDF and cosine similarity.
- Compare category and geographic proximity.
- Keep potential matches visible for administrator review.

## Phase 10: Upvotes and priority scoring

- Add unique resident upvotes.
- Implement a transparent explainable priority score.

## Phase 11: Analytics and administration

- Build charts and a protected administrator dashboard.
- Add audit logging.

## Phase 12: Security and application testing

- Complete authorization, upload, AI failure and database tests.
- Review headers, rate limits and privacy behavior.

## Phase 13: Vercel and PostgreSQL deployment

- Add Neon PostgreSQL and Vercel Blob.
- Test Vercel build and deployment configuration.

## Phase 14: Documentation and final improvements

- Finalize deployment and usage documentation.
- Run the complete test suite and prepare demonstrations.
