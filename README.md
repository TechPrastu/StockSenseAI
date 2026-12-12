# StockSenseAI

StockSenseAI is a web application and command-line tool for Indian stock market insights. It combines live NSE and Yahoo Finance data with AI-powered forecasting, modern dashboard UX, and automated CI workflows.

## Features

- **Live Market Indexes**: Home page displays live NSE index cards, including NIFTY, BANK NIFTY, FIN NIFTY, SENSEX, and MIDCP NIFTY.
- **Stock Search & Preview**: Search by ticker or company name, select a matching exchange ticker, and preview live stock prices.
- **Unified Research Workspace**: Use one page for company snapshots, price charts, financial statements, profile data, and model-generated stock analysis.
- **Company Research**: Open `/company?symbol=AMBER&exchange=NSE` for company research; `/dashboard` is an alias to the same React workspace.
- **Top Searched Stocks**: Frequently searched NSE stocks remain available in the workspace’s Analysis tab.
- **Custom Themes**: Light and dark theme support for better readability.
- **Responsive React UI**: React and Vite frontend with Flask API integration; production assets are served by Flask.
- **AI Predictions**: Historical model-based insights and direction forecasts for selected stocks.
- **CLI Support**: Use the command-line interface for quick stock lookup and AI-driven insights.
- **GitHub Actions CI**: Workflow coverage includes Python test and lint pipelines with Python 3.12 support.

## Project Structure

```text
StockSenseAI
├── .github
│   └── workflows
│       ├── python-package.yml
│       └── python-test.yml
├── ai
│   ├── __init__.py
│   ├── logger.py
│   ├── patterns.json
│   ├── predictor.py
│   └── utils.py
├── static
│   └── style.css
├── frontend
│   ├── src
│   │   └── components
│   │       └── CompanyResearchPage.jsx
│   ├── package.json
│   └── vite.config.js
├── templates
│   ├── dashboard.html
│   └── home.html
├── tests
│   ├── __init__.py
│   ├── test_exchange_selection.py
│   └── test_predictor.py
├── cli_app.py
├── inspect_yq.py
├── stock_web_app.py
├── test_data.py
├── requirements.txt
└── README.md
```

## Installation

1. Clone the repository:
   ```bash
   git clone https://github.com/TechPrastu/StockSenseAI.git
   cd StockSenseAI
   ```

2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

3. Install Node.js 22.20.0 (or a compatible Node.js 22 release) to build the React frontend.

## Usage

### Web Application

For frontend development with Vite, start Flask in one terminal:
   ```bash
   python stock_web_app.py
   ```

Then start Vite in another terminal:
   ```bash
   cd frontend
   npm ci
   npm run dev
   ```

Open `http://127.0.0.1:5173/`. Vite proxies API requests to Flask at `http://127.0.0.1:5000`; set
`VITE_API_PROXY_TARGET` in `frontend/.env.local` if Flask runs at a different address.
Search by symbol (for example `AMBER`) to open the common Research workspace. Direct links use
`/company?symbol=AMBER&exchange=NSE`; `/dashboard?symbol=AMBER&exchange=NSE` opens the same page
for compatibility. The Analysis tab retains investment-horizon selection, model insights,
technical/fundamental analysis, and top-searched stocks. Company details and model analysis are
loaded independently, so a failed analysis request does not block the rest of the research page.
If running Flask without Vite and `frontend/dist` has not been built, the company page returns an
explicit build-required response; `/dashboard` continues to serve the legacy Flask template fallback
until the React frontend is built.

To build the frontend and serve it from Flask, run:
   ```bash
   cd frontend
   npm ci
   npm run build
   cd ..
   python stock_web_app.py
   ```
Then open `http://127.0.0.1:5000/`. If `frontend/dist` is absent, Flask continues to serve the
legacy templates. `VITE_API_BASE_URL` can be set at build time when the frontend is hosted separately;
the API host must allow requests from that frontend origin.

### Accounts and private portfolios

Open `/account` to register or sign in. Registration uses a username and a password of at least
12 characters. An optional mobile number is stored as an unverified profile identifier; it is not
used to sign in and no SMS or phone verification is provided. Passwords are stored as Werkzeug
password hashes. Account sessions are server-side and use the configured relational database; all
state-changing account requests require a CSRF token.

Locally, account data defaults to SQLite at `instance/account_data.sqlite3`. Set `SECRET_KEY` and
`DATABASE_URL` using the names in `.env.example` when configuring another environment. On startup,
the initial account schema is created with SQLAlchemy `create_all`; there is no migration history yet.
Back up the account database independently from market-data caches before deploying schema changes.

**Production requires durable PostgreSQL.** Configure `DATABASE_URL` with a PostgreSQL connection
URL and set a long, random `SECRET_KEY` in the deployment's secret environment. The Render Blueprint
marks both values as operator-supplied secrets. If `DATABASE_URL` is absent in production, private
account APIs return 503 rather than using the service's ephemeral filesystem; public market research
continues to work. The currently configured Render Free service does not provision durable PostgreSQL
storage on its own, so provision and attach a durable database before enabling user accounts. Do not
use a SQLite file on Render's ephemeral filesystem for private user data.

Portfolios and a separate watchlist support stocks, ETFs, and mutual funds as distinct instrument
types. Holdings preserve the entered quantity and optional average cost; unavailable values remain
unavailable. Current market research providers are equity-focused, so the portfolio MVP does not
claim reliable ETF or mutual-fund history/technical analysis. No prices or returns are inferred from
holdings.

**CAS import is not enabled.** CDSL/NSDL CAS PDFs vary by depository, export version, and encryption.
The file extension alone does not establish a validated parser. The account page clearly marks import
as unavailable until a synthetic, non-sensitive representative PDF fixture can validate one specific
variant. This release has no upload endpoint and stores no statement files or CAS contents.

### Deploy from GitHub for access on any device

GitHub stores the source code, while Render runs the Flask web server. The root-level `render.yaml`
configures a Render Free web service using Gunicorn.

1. Push this repository, including `render.yaml` and `requirements.txt`, to GitHub.
2. Sign in to [Render](https://render.com/) and connect your GitHub account.
3. In the Render Dashboard, choose **New → Blueprint**, select this repository, and apply the
   `render.yaml` configuration.
4. Wait for the first build and deploy to finish. Render will provide a public `*.onrender.com`
   address that you can open from any device. Keep automatic deploys enabled to deploy future GitHub
   commits.

This config uses Python 3.12 and Gunicorn, not Flask's development server. The app does not currently
require API keys to start.

### Market-data availability

Market prices and company metadata are best-effort data from Yahoo Finance/yahooquery and NSE. The
application does not add retries for provider failures or attempt to work around rate limits. It
fetches metadata modules together, requests the NSE quote once per stock refresh, and uses an
on-demand per-stock cache rather than a continuously polling stock updater. Complete snapshots are
cached for 60 seconds; partial, stale, and unavailable results are cached for 5 minutes to prevent
repeated provider requests during an outage. Market-index snapshots refresh every 30 seconds during
market hours and every 5 minutes outside market hours.

Stock responses include `data_status` (`available`, `partial`, `stale`, or `unavailable`),
`data_status_message`, `data_sources`, and quote freshness/source fields. A stale response retains
the last known values and identifies them as cached; missing provider data is not replaced with
invented prices. `yfinance` historical requests use a 10-second timeout. The existing yahooquery and
nsetools clients do not expose a compatible per-call timeout through the current integration, so
their transport-level timeout remains a provider-library limitation. No replacement-provider
credentials are configured or required.

**Provider diagnostics:** At startup, the server logs its platform, service hostname, configured
region/country, Python and provider-library versions, and timezone. Provider calls log elapsed time,
empty results, exceptions, and (for NSE HTTP responses) status code, content type, and response
size. Response bodies and credentials are not logged. These diagnostics help distinguish an empty
provider response from a server exception, but do not by themselves reveal the country of the
outbound IP or a provider's unpublished rate limits.

Render does not document a runtime environment variable for a service's region. To include that
information in startup logs, set `APP_DEPLOY_REGION` and optionally `APP_COUNTRY_CODE` in the
service's Render environment, using the region shown in the Render Dashboard. Known Render regions
are Oregon, Ohio, and Virginia (US), Frankfurt (DE), and Singapore (SG); Render has no India region.
This is operator-provided deployment metadata, not IP geolocation. This Blueprint does not select a
region; new Blueprint services default to Oregon, but the existing service may have been selected
manually, so verify its location in Render. Render does not support moving an existing service to
another region; create a new service to change regions. See
[Render regions](https://render.com/docs/regions) and
[Render environment variables](https://render.com/docs/environment-variables).

Market-data providers can impose access, geographic, and request-frequency restrictions that vary
by deployment IP. A provider returning HTTP 401/403/429 or non-JSON content cannot be made reliable
by retrying or changing the server's reported country; use a provider that explicitly supports the
deployment and usage model.

**Free-tier limitations:** Render Free web services sleep after 15 minutes without traffic and can
take about a minute to wake on the next visit. Their filesystem is temporary, so cached models and
the top-searched-stock history can be lost when the service sleeps, restarts, or redeploys. Free
instances are intended for hobby/testing use, not production uptime. The site is public to anyone
with its URL; this app does not have user authentication, so do not add private data.

### Command-Line Interface (CLI)

Run stock lookups from the terminal:

```bash
python cli_app.py RELIANCE
python cli_app.py RELIANCE,TCS
python cli_app.py --help
```

## Testing

Run the Python unit tests:

```bash
python -m unittest discover -s tests -v
```

Build the React application with:

```bash
cd frontend
npm ci
npm run build
```

## Key Notes

- Home page now uses live index data and removes unsupported `GIFT NIFTY` cards.
- The React `/company` and `/dashboard` routes share one research workspace; the Analysis tab includes model output, investment-horizon controls, and top-searched stocks.
- Company research is available at `/company?symbol=<SYMBOL>&exchange=<NSE|BSE>` and includes source/freshness labels and an investment disclaimer.
- CI workflows were improved with YAML fixes, Python 3.12 support, and `actions/setup-python@v5` alignment.

## Contributing

Contributions are welcome! Please open an issue or submit a pull request for any enhancements or bug
fixes.

## Recent Changes

- CI updates: added Python 3.12 to the test matrix, upgraded `actions/setup-python` to `v5`, and
   migrated artifact uploads to `actions/upload-artifact@v4` with safe `if-no-files-found: ignore` to
   prevent failures when no artifacts are produced.
- Dashboard/UI: removed unsupported index "GIFT NIFTY" from the home page and renamed the
   dashboard "Peer Comparison" section to "Top Searched Stocks" to better reflect displayed data.
- Tests: fixed a missing `pattern_title` field returned by `ai.predictor.StockPredictor.get_insights()`
   which resolved a unit test expectation.
- Branch workflow: please avoid committing directly to `main`; create a feature branch and open a PR
   for changes (example branch name: `fix/ci-upload-artifact-v4`).

If you'd like, I can open a small PR with only this README update on the current feature branch.
Contributions are welcome! Please open an issue or submit a pull request for new features, bug fixes, or documentation updates.

## License

This repository does not currently specify a license. Add one if you want to share the project publicly.


