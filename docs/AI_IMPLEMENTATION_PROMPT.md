# StockSenseAI Account and Portfolio MVP

## Status

**Foundational vertical slice implemented; the full account, research, and CAS release is not complete.**
This checklist records what is in the repository and what remains before the original product goal
can be considered finished.

## Implemented

- [x] Flask registration, sign-in, and sign-out using username/password. Passwords are Werkzeug
  hashes; mobile number is optional, unverified, and not a login method.
- [x] Server-side SQLAlchemy sessions with HttpOnly/SameSite cookies, session rotation on
  authentication, and CSRF checks for state-changing account requests.
- [x] Relational user, portfolio, holding, and watchlist storage. Local/test storage uses SQLite;
  production private APIs require PostgreSQL and fail closed if `DATABASE_URL` is absent.
- [x] Account-scoped portfolio create/rename/delete, holding add/remove, and separate watchlist
  add/remove. Server validation, unique constraints, transactions, and owner-filtered lookups
  prevent duplicate records and cross-user ID access.
- [x] Holdings and watchlists distinguish stocks, ETFs, and mutual funds. Quantity and optional
  average cost are preserved; missing cost is shown as unavailable.
- [x] `/account` UI and type-aware research navigation. Stocks open the existing stock research
  view; ETF and mutual-fund views explicitly report unavailable price/NAV history and do not invent
  charts, returns, or indicators.
- [x] Deployment configuration names `SECRET_KEY` and `DATABASE_URL`; `.env.example` contains
  variable names only. `README.md` documents local setup, production storage requirements, and
  current limitations.
- [x] Focused tests cover authentication, CSRF, password hashing, CRUD, supported instrument types,
  duplicate handling, and cross-user read/mutation attempts. Full Python tests and frontend build
  passed at the time of this update.

## Remaining TODOs

### Production readiness

- [ ] Provision and configure a durable PostgreSQL database and production `SECRET_KEY` for the
  deployment. The current Render Free service does not provision durable account storage.
- [ ] Verify PostgreSQL startup, persistence across restarts, session expiry, and operational
  backups/restore in the deployed environment.
- [ ] Add a migration tool/history before changing the initialized schema. Current startup uses
  `SQLAlchemy.create_all()` for initial tables; it does not migrate existing schemas.

### Holdings and instrument research

- [ ] Add UI controls for optional acquisition date and notes, which the API/schema can already
  store; decide whether holdings need an edit/update flow in addition to add/remove.
- [ ] Integrate validated ETF price-history and mutual-fund NAV providers before showing those data.
  Until then, keep the current explicit unavailable states; do not apply equity or intraday
  assumptions to mutual funds.
- [ ] For each newly supported instrument provider, display source, freshness, and indicator
  calculation timeframe, and add tests for available and unavailable data states.

### CAS import — deferred

- [ ] Implement CAS upload only after a non-sensitive synthetic fixture identifies one specific,
  representative CDSL/NSDL PDF variant. “PDF” alone is not a sufficiently precise parser
  specification; do not claim support for all CAS PDFs.
- [ ] Then add authenticated upload validation (including size, malformed, encrypted, and unsupported
  files), parse-to-review with correction/exclusion, and atomic confirmation into a selected
  portfolio.
- [ ] Detect and explain duplicates, preserve only non-sensitive parse metadata, and delete temporary
  files immediately. Never add real customer statements or personal data to source control or tests.
- [ ] Add focused parser, review, confirmation, invalid-upload, and duplicate-import tests before
  enabling the upload UI or endpoint.

## Acceptance checklist

- [x] Existing signed-out stock search and research remain available.
- [x] Two users cannot read or mutate each other’s portfolios, holdings, or watchlists by changing
  request IDs.
- [x] A signed-in user can manage multiple portfolios and a separate watchlist for all three
  instrument types.
- [ ] Production account data is backed by a provisioned durable PostgreSQL database.
- [ ] Supported ETF/mutual-fund providers and their research calculations are implemented and
  validated.
- [ ] A specific CAS PDF variant can be reviewed and imported once, with invalid and duplicate cases
  handled safely.
- [x] No CAS file is accepted or retained by this release; passwords are never stored in plaintext.
- [x] Python tests pass, the frontend builds, and setup/limitations are documented.
