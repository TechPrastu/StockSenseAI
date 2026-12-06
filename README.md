# StockSenseAI

StockSenseAI is a web application and command-line tool for Indian stock market insights. It combines live NSE and Yahoo Finance data with AI-powered forecasting, modern dashboard UX, and automated CI workflows.

## Features

- **Live Market Indexes**: Home page displays live NSE index cards, including NIFTY, BANK NIFTY, FIN NIFTY, SENSEX, and MIDCP NIFTY.
- **Stock Search & Preview**: Search symbols with autocomplete and preview live stock prices instantly.
- **Dashboard Analytics**: View stock overview, company essentials, price charts, historical trend data, and AI prediction insights.
- **Top Searched Stocks**: Dashboard highlights frequently searched NSE stocks as a “Top Searched Stocks” table.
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
- Dashboard no longer shows a misleading peer comparison section — it now displays top searched stocks.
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


