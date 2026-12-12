# AI Development Prompt: StockSenseAI Account and Portfolio MVP

Copy the prompt below into an AI coding agent working in this repository.

---

## Prompt

You are implementing the first account and portfolio-management release for **StockSenseAI**, an existing Indian-market research application. Work in the existing repository; do not generate a separate demo app or replace the current product.

### Start by understanding the project

- Read `README.md`, `stock_web_app.py`, the React app under `frontend/src`, `frontend/src/api.js`, `requirements.txt`, and the existing Python tests before changing code.
- The current product uses Flask for its API and serves the React 19/Vite frontend. Existing market research and stock-analysis behavior must continue to work for signed-out visitors.
- There is currently no authentication. Do not treat process memory, browser storage, or the existing market-data cache as durable or secure user storage.
- Follow existing naming, formatting, error-handling, and UI conventions. Keep changes focused and explain any new dependency or migration approach.

### Goal

Add a secure, usable MVP that lets each user maintain private investment data, research stocks/ETFs/mutual funds, and import supported holdings from a CDSL/NSDL consolidated account statement (CAS).

### Functional requirements

1. **Accounts and sign-in**
   - Add registration, sign-in, sign-out, and account-scoped data access.
   - Support username and password as the baseline. Design the user model so a mobile number can be added as an optional login identifier; do not claim phone verification or SMS login unless a real, configured verification flow exists.
   - Hash passwords with a standard password-hashing library. Never store or log plaintext passwords, session secrets, CAS contents, or financial account identifiers.
   - Use secure server-side session handling or an equivalent established approach, with appropriate cookie settings and CSRF protection for state-changing requests. Enforce authorization on every private API endpoint; hiding UI is not authorization.
   - Preserve access to public market research while signed out. Clearly gate personal watchlists, portfolios, holdings, and CAS imports behind authentication.

2. **Watchlists, portfolios, and holdings**
   - Let each user create, rename, and delete multiple named portfolios (for example, separate family or investment accounts). A user may create and manage multiple portfolios independently.
   - Each portfolio can contain holdings in Indian stocks, ETFs, and mutual funds, with instrument type, a stable provider/security identifier where available, units/quantity, average purchase price or cost basis when available, and optional acquisition date/notes where appropriate.
   - Support adding/removing instruments in a personal watchlist, independently from holdings.
   - Keep all records strictly scoped to their owner. Validate inputs, prevent cross-user ID access, and use database constraints/transactions to avoid duplicate or partially written records.
   - Do not invent prices, returns, cost basis, or missing CAS values. Show unavailable data explicitly.

3. **Instrument research and technical analysis**
   - Allow selecting a stock, ETF, or mutual fund from search/watchlist/portfolio and opening its research view.
   - Reuse the current stock research and analysis paths where applicable. Extend instrument handling in a way that distinguishes stock, ETF, and mutual fund instead of assuming every symbol is an equity ticker.
   - Display available instrument details, price history/chart, and supported technical indicators (for example moving averages, RSI, and MACD) with their calculation timeframe and data freshness/source. Do not present unavailable or unsupported indicators as calculated.
   - For mutual funds, use appropriate NAV/history data when available; do not apply exchange-stock assumptions or unsupported intraday analysis. Provide a clear unavailable-data state when the current providers do not supply reliable data.
   - Label analysis as informational, identify data sources/timestamps, and do not present it as personalized financial advice or a guaranteed prediction.

4. **CAS import**
   - Provide an authenticated upload flow for supported CDSL/NSDL CAS statement files. Accept only explicitly supported formats, validate file size/type, and handle malformed, encrypted, or unsupported files with a clear actionable error.
   - Treat statements as highly sensitive financial documents: process securely, never log file contents, and delete temporary uploads immediately after parsing. Do not retain the original statement unless a separately reviewed product requirement explicitly requires it.
   - Parse into a review screen first. Show the detected instrument, identifier, quantity/units, and available cost/transaction fields; let the user correct, exclude, or confirm entries before writing any holdings.
   - Import atomically into a user-selected portfolio. Detect likely duplicates and explain how they will be handled; do not silently double holdings. Preserve source/parse metadata needed for auditability without retaining sensitive raw document contents.
   - Implement parsers only for formats that can be validated with representative, non-sensitive fixtures. Do not claim compatibility with every CAS variant. Never add real customer statements or personal data to the repository or tests.

### Engineering and security constraints

- Use persistent, relational storage for user and portfolio data. Inspect the deployment configuration before selecting a production database: support a durable configured database in deployed environments and a practical local/test setup. Do not rely on an ephemeral deployment filesystem for production user data.
- Add schema migrations or the repository-appropriate schema initialization mechanism. Keep market-data caching separate from account data.
- Validate and normalize all user-controlled values on the server. Use parameterized database operations and safe upload handling. Avoid exposing whether another user's records exist.
- Keep secrets/configuration in environment variables; update `.env.example` or deployment documentation with names only, never real values.
- Add focused tests for authentication and authorization boundaries, portfolio/watchlist CRUD, supported instrument types, CAS parsing/review/confirmation, invalid uploads, and duplicate handling. Include tests proving one user cannot read or modify another user's data.
- Update `README.md` with setup/configuration, migrations, supported CAS formats and limitations, and security/data-retention behavior.
- Run the relevant Python tests and frontend build (and any new focused checks). Fix regressions without weakening existing behavior.

### Suggested implementation order

1. Establish persistent data models and migrations.
2. Add registration/session flows and authorization tests.
3. Implement owner-scoped watchlists, named portfolios, and holdings APIs/UI.
4. Extend research selection to stock, ETF, and mutual-fund instruments, reusing existing analysis where valid.
5. Add secure CAS upload, parser fixtures, review/confirmation flow, and duplicate-safe import.
6. Document configuration and limitations; run tests and build.

### Acceptance criteria

- Existing signed-out stock search and research still function.
- Two different users cannot see or mutate one another's watchlists, portfolios, holdings, or imports, including by changing request IDs.
- A signed-in user can maintain multiple named portfolios and a separate watchlist containing supported instrument types.
- Selecting a supported instrument opens research with correctly scoped analysis and explicit unavailable-data states where needed.
- A supported CAS can be uploaded, reviewed, edited/excluded, and imported once into the selected portfolio; invalid, encrypted, unsupported, or duplicate input does not silently create incorrect holdings.
- No raw CAS file or plaintext password is persisted or logged. Tests and documentation use only synthetic data.
- Automated tests pass, the frontend builds, and setup/limitations are documented.

Before implementation, report a short repository-specific plan and any blocking product decisions. Then implement the smallest complete, tested vertical slice; do not stop after producing a design or mock UI.

---
