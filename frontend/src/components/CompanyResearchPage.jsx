import { useEffect, useMemo, useState } from 'react';
import { formatPrice, getJson } from '../api.js';
import AnalysisReport from './AnalysisReport.jsx';
import SiteHeader from './SiteHeader.jsx';
import StockChart from './StockChart.jsx';
import StockSearch from './StockSearch.jsx';

const TABS = [
  ['overview', 'Overview'],
  ['analysis', 'Analysis'],
  ['financials', 'Financials'],
  ['shareholding', 'Shareholding'],
  ['peers', 'Peers'],
  ['profile', 'Company profile'],
];

const TIMEFRAMES = [
  ['swing', 'Swing (2–8 weeks)'],
  ['medium', 'Medium term (6–18 months)'],
  ['long', 'Long term (3+ years)'],
];

const FINANCIAL_METRICS = [
  ['Revenue', 'revenue', 'money'],
  ['Revenue YoY', 'revenue_yoy', 'percent'],
  ['Expenses', 'expenses', 'money'],
  ['Operating profit', 'operating_profit', 'money'],
  ['Operating margin', 'operating_margin', 'percent'],
  ['Interest', 'interest', 'money'],
  ['Depreciation', 'depreciation', 'money'],
  ['Profit before tax', 'profit_before_tax', 'money'],
  ['Tax', 'tax', 'money'],
  ['Net profit', 'net_profit', 'money'],
  ['Net margin', 'net_margin', 'percent'],
  ['Net profit YoY', 'net_profit_yoy', 'percent'],
  ['EPS', 'eps', 'eps'],
];

function formatAmount(value, currency) {
  if (value == null || !Number.isFinite(Number(value))) return 'Unavailable';
  return `${currency === 'INR' ? '₹' : `${currency || ''} `}${Number(value).toLocaleString('en-IN', {
    maximumFractionDigits: 2,
  })}`;
}

function formatMetric(value, type, currency) {
  if (value == null || !Number.isFinite(Number(value))) return 'Unavailable';
  if (type === 'percent') return `${Number(value) > 0 ? '+' : ''}${Number(value).toFixed(2)}%`;
  if (type === 'eps') return formatAmount(value, currency);
  return formatAmount(value, currency);
}

function EmptySection({ title, message }) {
  return (
    <section className="panel company-empty-section">
      <span className="eyebrow">{title}</span>
      <p>{message || 'This information is not available from the configured data sources.'}</p>
    </section>
  );
}

function ModelInsights({ insight = {} }) {
  const confidence = Number(insight.confidence);
  const cards = [
    ['Breakout', insight.breakout_confirmation || 'Breakout analysis unavailable.'],
    ['Direction', `${insight.direction || 'Unavailable'} ${insight.direction_symbol || ''}`],
    ['Forecast', insight.forecast || 'Forecast unavailable.'],
    ['Action advice', insight.advice || 'Advice unavailable.'],
  ];

  return (
    <section className="panel" aria-labelledby="model-insights-title">
      <div className="panel-heading compact-heading">
        <h2 id="model-insights-title">Model insights</h2>
        <span className="tag">Generated analysis</span>
      </div>
      <p className="company-footnote">
        These signals and forecasts are model-generated, not verified company guidance or facts.
      </p>
      <div className="insight-grid">
        {cards.map(([title, text]) => (
          <article className="insight-card" key={title}>
            <h3>{title}</h3>
            <p>{text}</p>
            {title === 'Direction' && Number.isFinite(confidence) && (
              <small>Model confidence: {(confidence * 100).toFixed(0)}%</small>
            )}
            {title === 'Forecast' && insight.predicted_next != null && (
              <small>Next estimate: {formatPrice(insight.predicted_next)}</small>
            )}
          </article>
        ))}
      </div>
    </section>
  );
}

function TopSearchedTable({ stocks = [] }) {
  return (
    <section className="panel table-panel">
      <div className="panel-heading">
        <div><span className="eyebrow">Community activity</span><h2>Top searched stocks</h2></div>
      </div>
      {stocks.length ? (
        <div className="table-scroll">
          <table aria-label="Top searched stocks">
            <thead>
              <tr><th scope="col">Symbol</th><th scope="col">Company</th><th scope="col">Sector</th><th scope="col">Price</th><th scope="col">Change</th></tr>
            </thead>
            <tbody>
              {stocks.map((stock) => {
                const change = Number(stock.change);
                const validChange = Number.isFinite(change);
                return (
                  <tr key={stock.symbol}>
                    <td><a className="table-symbol" href={`/company?${new URLSearchParams({ symbol: stock.symbol, exchange: 'NSE' })}`}>{stock.symbol}</a></td>
                    <td>{stock.name || 'N/A'}</td>
                    <td>{stock.sector || 'N/A'}</td>
                    <td>{stock.price === 'N/A' ? 'N/A' : formatPrice(stock.price)}</td>
                    <td className={validChange ? (change >= 0 ? 'positive' : 'negative') : ''}>
                      {validChange ? `${change > 0 ? '+' : ''}${change.toFixed(2)}%` : 'N/A'}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : <p className="muted">No search activity is available yet.</p>}
    </section>
  );
}

function FinancialTable({ financials, period, onPeriodChange }) {
  const rows = financials?.[period] || [];
  return (
    <section className="panel company-financial-panel">
      <div className="panel-heading">
        <div>
          <span className="eyebrow">Reported statements</span>
          <h2>Income statement</h2>
        </div>
        <div className="segmented-control" role="group" aria-label="Financial reporting period">
          {['quarterly', 'annual'].map((value) => (
            <button
              type="button"
              key={value}
              className={period === value ? 'active' : ''}
              aria-pressed={period === value}
              onClick={() => onPeriodChange(value)}
            >
              {value === 'quarterly' ? 'Quarterly' : 'Annual'}
            </button>
          ))}
        </div>
      </div>
      <div className="company-source-line">
        Source: {financials?.source || 'Not available'} · Currency: {financials?.currency || 'not reported'} ·
        {' '}As of {financials?.as_of || 'not available'}
      </div>
      {rows.length ? (
        <div className="table-scroll">
          <table aria-label={`${period} income statement`}>
            <thead>
              <tr>
                <th scope="col">Metric</th>
                {rows.map((row) => <th scope="col" key={row.period_end}>{row.period_end}</th>)}
              </tr>
            </thead>
            <tbody>
              {FINANCIAL_METRICS.map(([label, key, type]) => (
                <tr key={key}>
                  <th scope="row">{label}</th>
                  {rows.map((row) => (
                    <td key={`${key}-${row.period_end}`}>
                      {formatMetric(row[key], type, financials.currency)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="company-unavailable" role="status">
          {financials?.message || `No ${period} income-statement history was returned.`}
        </div>
      )}
      <p className="company-footnote">
        Figures are shown as reported by the provider; unavailable values are not estimated.
      </p>
    </section>
  );
}

export default function CompanyResearchPage({ theme, onToggleTheme }) {
  const initialParams = useMemo(() => new URLSearchParams(window.location.search), []);
  const symbol = (initialParams.get('symbol') || 'RELIANCE').trim().split(',')[0].toUpperCase();
  const [exchange, setExchange] = useState(initialParams.get('exchange')?.toUpperCase() === 'BSE' ? 'BSE' : 'NSE');
  const initialTimeframe = initialParams.get('timeframe');
  const [timeframe, setTimeframe] = useState(
    TIMEFRAMES.some(([value]) => value === initialTimeframe) ? initialTimeframe : 'swing',
  );
  const [company, setCompany] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const initialTab = initialParams.get('tab');
  const defaultTab = window.location.pathname.replace(/\/+$/, '') === '/dashboard' ? 'analysis' : 'overview';
  const [activeTab, setActiveTab] = useState(
    TABS.some(([value]) => value === initialTab) ? initialTab : defaultTab,
  );
  const [financialPeriod, setFinancialPeriod] = useState('quarterly');
  const [analysisRequested, setAnalysisRequested] = useState(
    initialTab === 'analysis' || (!initialTab && defaultTab === 'analysis'),
  );
  const [analysis, setAnalysis] = useState(null);
  const [analysisLoading, setAnalysisLoading] = useState(false);
  const [analysisError, setAnalysisError] = useState('');

  useEffect(() => {
    document.title = `StockSense AI | ${symbol} company research`;
    let active = true;
    let controller;

    async function refreshCompany(showLoading = false) {
      controller?.abort();
      const requestController = new AbortController();
      controller = requestController;
      if (showLoading) setLoading(true);
      setError('');
      try {
        const data = await getJson('/api/company', {
          params: { symbol, exchange },
          signal: requestController.signal,
        });
        if (!active || requestController.signal.aborted) return;
        setCompany(data);
        if (data.selected_exchange) {
          setExchange(data.selected_exchange);
          const nextUrl = new URL(window.location.href);
          nextUrl.searchParams.set('exchange', data.selected_exchange);
          window.history.replaceState({}, '', nextUrl);
        }
      } catch (requestError) {
        if (active && requestError.name !== 'AbortError') {
          setError(requestError.message || 'Company data could not be loaded.');
        }
      } finally {
        if (active && !requestController.signal.aborted) setLoading(false);
      }
    }

    refreshCompany(true);
    const timer = window.setInterval(() => refreshCompany(), 60000);
    return () => {
      active = false;
      window.clearInterval(timer);
      controller?.abort();
    };
  }, [exchange, symbol]);

  useEffect(() => {
    if (!analysisRequested) return undefined;
    const controller = new AbortController();
    setAnalysis(null);
    setAnalysisError('');
    setAnalysisLoading(true);
    getJson('/api/dashboard', {
      params: { symbol, exchange, timeframe },
      signal: controller.signal,
    })
      .then((data) => {
        if (controller.signal.aborted) return;
        setAnalysis(data);
        if (data.selected_exchange && data.selected_exchange !== exchange) {
          setExchange(data.selected_exchange);
          const nextUrl = new URL(window.location.href);
          nextUrl.searchParams.set('exchange', data.selected_exchange);
          window.history.replaceState({}, '', nextUrl);
        }
      })
      .catch((requestError) => {
        if (!controller.signal.aborted && requestError.name !== 'AbortError') {
          setAnalysisError(requestError.message || 'Model-based analysis could not be loaded.');
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setAnalysisLoading(false);
      });
    return () => controller.abort();
  }, [analysisRequested, exchange, symbol, timeframe]);

  function updateQuery(key, value) {
    const nextUrl = new URL(window.location.href);
    nextUrl.searchParams.set(key, value);
    window.history.replaceState({}, '', nextUrl);
  }

  function selectTab(value) {
    setActiveTab(value);
    updateQuery('tab', value);
    if (value === 'analysis') setAnalysisRequested(true);
  }

  if (loading && !company) {
    return (
      <div className="site-shell">
        <SiteHeader activePage="research" theme={theme} onToggleTheme={onToggleTheme} />
        <main><div className="state-card loading-state" role="status"><span className="spinner" />Loading company research…</div></main>
      </div>
    );
  }
  if (error && !company) {
    return (
      <div className="site-shell">
        <SiteHeader activePage="research" theme={theme} onToggleTheme={onToggleTheme} />
        <main><div className="state-card state-error" role="alert"><strong>Company research is unavailable</strong><span>{error}</span><a className="button-secondary" href="/">Back to markets</a></div></main>
      </div>
    );
  }

  const stock = company?.stock || {};
  const profile = company?.company_profile || {};
  const essentials = stock.company_essentials || {};
  const summary = stock.price_summary || {};
  const priceChange = Number(stock.price_change);
  const hasChange = stock.price_change != null && Number.isFinite(priceChange);
  const dataStatus = company?.data_status || 'unavailable';
  const metrics = [
    ['Market cap', essentials.market_cap],
    ['P/E', essentials.pe_ratio],
    ['P/B', essentials.pb_ratio],
    ['EPS', essentials.eps],
    ['Book value', essentials.book_value],
    ['Total debt', essentials.debt],
    ['Cash', essentials.cash],
    ['52-week high', summary.week_high],
    ['52-week low', summary.week_low],
  ];

  return (
    <div className="site-shell">
      <SiteHeader activePage="research" theme={theme} onToggleTheme={onToggleTheme} />
      <main className="company-page">
        <section className="company-toolbar panel">
          <div className="company-search-heading">
            <span className="eyebrow">Company research</span>
            <h1>Research workspace</h1>
          </div>
          <StockSearch
            compact
            initialSymbol={symbol}
            exchange={exchange}
            action="/company"
            onExchangeChange={setExchange}
            timeframe={timeframe}
          />
        </section>

        {company?.exchange_fallback && (
          <div className="notice-banner" role="status">
            No quote was returned on {company.requested_exchange}; showing {company.selected_exchange} data.
          </div>
        )}
        {error && <div className="notice-banner notice-error" role="status">{error} Showing the last available snapshot.</div>}

        <section className="company-hero panel">
          <div className="company-identity">
            <div className="company-title-row">
              <div>
                <span className="eyebrow">Indian equities · {profile.exchange || exchange}</span>
                <h1>{profile.company_name || symbol}</h1>
              </div>
              <span className={`company-status status-${dataStatus}`} role="status">
                {dataStatus === 'available' ? 'Provider data available' : dataStatus === 'stale' ? 'Cached / stale data' : dataStatus === 'partial' ? 'Partial data' : 'Data unavailable'}
              </span>
            </div>
            <div className="company-meta">
              <span className="ticker-badge">{profile.exchange || exchange}: {symbol}</span>
              {profile.sector && <span>{profile.sector}</span>}
              {profile.industry && <span>{profile.industry}</span>}
            </div>
            <p>{profile.summary || 'A verified business description is not available from the current provider.'}</p>
          </div>
          <div className="company-quote">
            <span className="eyebrow">Latest provider value</span>
            <strong>{formatPrice(stock.current_price)}</strong>
            <span className={`quote-change ${hasChange ? (priceChange >= 0 ? 'positive' : 'negative') : ''}`}>
              {hasChange
                ? `${priceChange >= 0 ? '+' : ''}${formatPrice(priceChange)} (${stock.price_change_percent == null ? 'N/A' : `${(Number(stock.price_change_percent) * 100).toFixed(2)}%`})`
                : 'Price change unavailable'}
            </span>
            <small>{profile.exchange || exchange} · {stock.market_time || 'Market time unavailable'}</small>
            <small>Updated {stock.value_updated_at || stock.data_checked_at || 'Awaiting provider update'}</small>
          </div>
        </section>

        {dataStatus !== 'available' && (
          <div className={`company-data-notice ${dataStatus === 'stale' ? 'is-stale' : ''}`} role="status">
            {company?.data_status_message || 'Some or all company data is unavailable.'}
            {stock.data_sources?.length > 0 && <span> Sources: {stock.data_sources.join(', ')}.</span>}
          </div>
        )}

        <nav className="company-tabs" aria-label="Company research sections" role="tablist">
          {TABS.map(([value, label]) => (
            <button
              type="button"
              key={value}
              role="tab"
              aria-selected={activeTab === value}
              className={activeTab === value ? 'active' : ''}
              onClick={() => selectTab(value)}
            >
              {label}
            </button>
          ))}
        </nav>

        <section role="tabpanel" className="company-tab-content">
          {activeTab === 'overview' && (
            <>
              <div className="company-overview-grid">
                <StockChart
                  symbol={symbol}
                  exchange={company?.selected_exchange || exchange}
                  initialData={stock.hist_json || []}
                  theme={theme}
                  initialDataStatus={stock.data_status}
                  initialDataMessage={stock.data_status_message}
                  initialDataSources={stock.data_sources || []}
                />
                <section className="panel company-metrics-panel">
                  <div className="panel-heading compact-heading"><h2>Key metrics</h2></div>
                  <div className="company-metrics-grid">
                    {metrics.map(([label, value]) => (
                      <div className="company-metric" key={label}>
                        <span>{label}</span>
                        <strong>{value == null || value === '' || value === 'N/A' ? 'Unavailable' : value}</strong>
                      </div>
                    ))}
                  </div>
                  <p className="company-footnote">Provider-reported values · Source: {stock.data_sources?.join(', ') || 'not available'}</p>
                </section>
              </div>
              <div className="company-lower-grid">
                <section className="panel">
                  <span className="eyebrow">Business overview</span>
                  <h2>What the company does</h2>
                  <p>{profile.summary || 'A company description is not available from the configured data sources.'}</p>
                  <p className="company-source-line">Source: Yahooquery / Yahoo Finance company profile where supplied.</p>
                </section>
                <EmptySection
                  title="News & corporate activity"
                  message={company?.related_activity?.message}
                />
              </div>
            </>
          )}
          {activeTab === 'financials' && (
            <FinancialTable
              financials={company?.financials}
              period={financialPeriod}
              onPeriodChange={setFinancialPeriod}
            />
          )}
          {activeTab === 'analysis' && (
            <>
              <section className="panel analysis-controls">
                <div>
                  <span className="eyebrow">Model-based research</span>
                  <h2>Stock analysis</h2>
                  <p className="company-footnote">
                    Generated indicators and scenarios are not verified company guidance or facts.
                  </p>
                </div>
                <label className="timeframe-select">
                  <span>Investment horizon</span>
                  <select
                    value={timeframe}
                    onChange={(event) => {
                      setTimeframe(event.target.value);
                      updateQuery('timeframe', event.target.value);
                    }}
                  >
                    {TIMEFRAMES.map(([value, label]) => <option value={value} key={value}>{label}</option>)}
                  </select>
                </label>
              </section>
              {analysisLoading ? (
                <div className="state-card loading-state" role="status">
                  <span className="spinner" />Loading model-based analysis…
                </div>
              ) : analysisError ? (
                <div className="state-card state-error" role="alert">
                  <strong>Stock analysis is unavailable</strong>
                  <span>{analysisError}</span>
                  <p>Company price history, financials, and profile remain available in the other tabs.</p>
                </div>
              ) : analysis ? (
                <>
                  {analysis.exchange_fallback && (
                    <div className="notice-banner" role="status">
                      No analysis quote was returned on {analysis.requested_exchange}; showing {analysis.selected_exchange} data.
                    </div>
                  )}
                  <ModelInsights insight={analysis.insight || {}} />
                  <section className="analysis-report-wrapper">
                    <div className="company-source-line">
                      Generated technical and fundamental analysis · Horizon: {analysis.timeframe_labels?.[timeframe] || timeframe}
                    </div>
                    <AnalysisReport
                      report={analysis.techno_fundamental}
                      stock={analysis.stock || stock}
                      timeframeLabel={analysis.timeframe_labels?.[timeframe] || timeframe}
                    />
                  </section>
                  <TopSearchedTable stocks={analysis.peer_stocks || []} />
                </>
              ) : (
                <div className="state-card" role="status">Open this tab to load model-based analysis.</div>
              )}
            </>
          )}
          {activeTab === 'shareholding' && (
            <EmptySection
              title="Shareholding by reporting period"
              message={company?.shareholding?.message}
            />
          )}
          {activeTab === 'peers' && (
            <EmptySection title="Comparable companies" message={company?.peers?.message} />
          )}
          {activeTab === 'profile' && (
            <section className="panel company-profile-panel">
              <div className="panel-heading"><div><span className="eyebrow">Sourced company details</span><h2>Company profile</h2></div></div>
              <dl className="company-profile-list">
                <div><dt>Sector</dt><dd>{profile.sector || 'Unavailable'}</dd></div>
                <div><dt>Industry</dt><dd>{profile.industry || 'Unavailable'}</dd></div>
                <div><dt>Exchange</dt><dd>{profile.exchange || exchange}</dd></div>
                <div><dt>Symbol</dt><dd>{symbol}</dd></div>
                <div><dt>Website</dt><dd>{profile.website ? <a href={profile.website} target="_blank" rel="noopener noreferrer">{profile.website}</a> : 'Unavailable'}</dd></div>
                <div><dt>Phone</dt><dd>{profile.phone || 'Unavailable'}</dd></div>
                <div><dt>Address</dt><dd>{profile.address || 'Unavailable'}</dd></div>
                <div><dt>Employees</dt><dd>{profile.employees ? Number(profile.employees).toLocaleString('en-IN') : 'Unavailable'}</dd></div>
                <div><dt>Data source</dt><dd>{stock.data_sources?.join(', ') || 'Unavailable'}</dd></div>
                <div><dt>Latest provider data</dt><dd>{company?.data_updated_at || 'Unavailable'}</dd></div>
              </dl>
              <EmptySection title="Segments & management" message={`${company?.segments?.message || ''} ${company?.management?.message || ''}`} />
            </section>
          )}
        </section>

        <aside className="company-disclaimer">
          Information is provided for educational purposes only and is not personalized investment advice or a recommendation to buy or sell any security. Market data may be delayed, incomplete, or stale; verify important information with official company and exchange disclosures.
        </aside>
      </main>
      <footer className="site-footer">StockSense AI · Company data and price history are subject to provider availability.</footer>
    </div>
  );
}
