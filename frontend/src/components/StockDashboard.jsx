import { useEffect, useMemo, useState } from 'react';
import { finiteNumber, formatPrice, getJson } from '../api.js';
import AnalysisReport from './AnalysisReport.jsx';
import SiteHeader from './SiteHeader.jsx';
import StockChart from './StockChart.jsx';
import StockSearch from './StockSearch.jsx';

const TIMEFRAMES = [
  ['swing', 'Swing (2–8 weeks)'],
  ['medium', 'Medium term (6–18 months)'],
  ['long', 'Long term (3+ years)'],
];

function EssentialGrid({ title, items, className = '' }) {
  return (
    <section className={`panel detail-panel ${className}`}>
      <div className="panel-heading compact-heading"><h2>{title}</h2></div>
      <div className="metric-grid">
        {items.map(([label, value]) => (
          <div className="metric-tile" key={label}>
            <span>{label}</span>
            <strong>{value == null || value === '' ? 'N/A' : value}</strong>
          </div>
        ))}
      </div>
    </section>
  );
}

function InsightCards({ insight = {}, unavailable = false }) {
  if (unavailable) {
    return (
      <section className="panel" aria-labelledby="insights-title">
        <div className="panel-heading compact-heading"><h2 id="insights-title">AI insights</h2><span className="tag">Unavailable</span></div>
        <p className="muted">AI predictions are withheld because no usable market data is available.</p>
      </section>
    );
  }

  const items = [
    { icon: '↗', title: 'Breakout', text: insight.breakout_confirmation || 'Breakout confirmation unavailable.' },
    { icon: '◎', title: 'Direction', text: `${insight.direction || 'No direction available.'} ${insight.direction_symbol || ''}` },
    { icon: '⌁', title: 'Forecast', text: insight.forecast || 'Forecast unavailable.' },
    { icon: '✦', title: 'Action advice', text: insight.advice || 'Advice unavailable.' },
  ];

  return (
    <section className="panel" aria-labelledby="insights-title">
      <div className="panel-heading compact-heading"><h2 id="insights-title">AI insights</h2><span className="tag">Model-based</span></div>
      <div className="insight-grid">
        {items.map((item) => (
          <article className="insight-card" key={item.title}>
            <h3><span aria-hidden="true">{item.icon}</span>{item.title}</h3>
            <p>{item.text}</p>
            {item.title === 'Direction' && insight.confidence != null && (
              <small>Confidence: {(Number(insight.confidence) * 100).toFixed(0)}%</small>
            )}
            {item.title === 'Forecast' && insight.predicted_next != null && (
              <small>Next estimate: {formatPrice(insight.predicted_next)}</small>
            )}
            {item.title === 'Action advice' && insight.trailing_stop_pct != null && (
              <small>Trailing stop: {insight.trailing_stop_pct}%</small>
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
                    <td>
                      <a
                        className="table-symbol"
                        href={`/dashboard?${new URLSearchParams({ symbol: stock.symbol, exchange: 'NSE' }).toString()}`}
                      >
                        {stock.symbol}
                      </a>
                    </td>
                    <td>{stock.name || 'N/A'}</td>
                    <td>{stock.sector || 'N/A'}</td>
                    <td title={stock.data_status_message || ''}>
                      {stock.price === 'N/A' ? 'N/A' : `₹${stock.price}`}
                      {stock.data_status === 'stale' && <small className="table-data-status">Cached</small>}
                    </td>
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

function LoadingPanel({ message = 'Loading stock analysis…' }) {
  return <div className="state-card loading-state" role="status"><span className="spinner" />{message}</div>;
}

export default function StockDashboard({ theme, onToggleTheme }) {
  const initialParams = useMemo(() => new URLSearchParams(window.location.search), []);
  const symbol = (initialParams.get('symbol') || 'RELIANCE').trim().split(',')[0].toUpperCase();
  const [exchange, setExchange] = useState(initialParams.get('exchange')?.toUpperCase() === 'BSE' ? 'BSE' : 'NSE');
  const [timeframe, setTimeframe] = useState(TIMEFRAMES.some(([value]) => value === initialParams.get('timeframe')) ? initialParams.get('timeframe') : 'swing');
  const [dashboard, setDashboard] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [activePeriod, setActivePeriod] = useState('1y');

  useEffect(() => {
    document.title = `StockSense AI | ${symbol} analysis`;
    const controller = new AbortController();
    setLoading(true);
    setError('');
    getJson('/api/dashboard', {
      params: { symbol, exchange, timeframe },
      signal: controller.signal,
    })
      .then((data) => {
        if (controller.signal.aborted) return;
        setDashboard(data);
        if (data.selected_exchange && data.selected_exchange !== exchange) {
          setExchange(data.selected_exchange);
          const nextUrl = new URL(window.location.href);
          nextUrl.searchParams.set('exchange', data.selected_exchange);
          window.history.replaceState({}, '', nextUrl);
        }
      })
      .catch((requestError) => {
        if (requestError.name !== 'AbortError') setError(requestError.message || 'Unable to load stock analysis.');
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [exchange, symbol, timeframe]);

  useEffect(() => {
    if (!dashboard) return undefined;
    let active = true;
    const timer = window.setInterval(() => {
      getJson('/stock_data', {
        params: { symbol, period: activePeriod, exchange },
      })
        .then((latest) => {
          if (!active) return;
          setError('');
          setDashboard((current) => current ? {
            ...current,
            stock: { ...current.stock, ...latest },
          } : current);
        })
        .catch((requestError) => {
          if (active) setError(requestError.message || 'Live quote refresh failed; showing the last available data.');
        });
    }, 60000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [activePeriod, dashboard?.symbol, exchange, symbol]);

  function updateQuery(key, value) {
    const nextUrl = new URL(window.location.href);
    nextUrl.searchParams.set(key, value);
    window.history.replaceState({}, '', nextUrl);
  }

  if (loading && !dashboard) {
    return (
      <div className="site-shell">
        <SiteHeader activePage="dashboard" theme={theme} onToggleTheme={onToggleTheme} />
        <main><LoadingPanel /></main>
      </div>
    );
  }

  if (error && !dashboard) {
    return (
      <div className="site-shell">
        <SiteHeader activePage="dashboard" theme={theme} onToggleTheme={onToggleTheme} />
        <main><div className="state-card state-error" role="alert"><strong>Couldn’t load this analysis</strong><span>{error}</span><a className="button-secondary" href="/">Back to markets</a></div></main>
      </div>
    );
  }

  const stock = dashboard?.stock || {};
  const profile = stock.stock_profile || {};
  const essentials = stock.company_essentials || {};
  const summary = stock.price_summary || {};
  const dataStatus = stock.data_status || 'unknown';
  const hasMarketData = finiteNumber(stock.current_price) !== null
    || (Array.isArray(stock.hist_json) && stock.hist_json.some((row) => finiteNumber(row?.Close) !== null));
  const marketDataUnavailable = dataStatus === 'unavailable' || !hasMarketData;
  const quoteLabel = stock.quote_status === 'provider'
    ? 'Provider quote'
    : stock.quote_status === 'historical'
      ? 'Latest available close'
      : stock.quote_status === 'unavailable'
        ? 'Quote unavailable'
        : 'Quote';
  const change = Number(stock.price_change);
  const priceChangeExists = stock.price_change != null && Number.isFinite(change);

  return (
    <div className="site-shell">
      <SiteHeader activePage="dashboard" theme={theme} onToggleTheme={onToggleTheme} />
      <main className="dashboard-page">
        <section className="dashboard-toolbar panel">
          <div className="dashboard-title">
            <span className="eyebrow">Stock analysis</span>
            <h1>Research workspace</h1>
          </div>
          <StockSearch
            compact
            initialSymbol={symbol}
            exchange={exchange}
            onExchangeChange={(value) => {
              setExchange(value);
              updateQuery('exchange', value);
            }}
            timeframe={timeframe}
          />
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

        {dashboard?.exchange_fallback && (
          <div className="notice-banner" role="status">
            No quote found on {dashboard.requested_exchange} for {symbol}; switched to {dashboard.selected_exchange}.
          </div>
        )}
        {dataStatus !== 'available' && dataStatus !== 'unknown' && (
          <div
            className={`notice-banner data-status-banner ${dataStatus === 'unavailable' ? 'notice-error' : ''}`}
            role="status"
          >
            <strong>{dataStatus === 'stale' ? 'Showing cached data. ' : dataStatus === 'partial' ? 'Partial market data. ' : 'Market data unavailable. '}</strong>
            {stock.data_status_message || 'Some market-data fields could not be retrieved.'}
            {stock.data_checked_at && <span> Last checked {stock.data_checked_at}.</span>}
          </div>
        )}
        {error && <div className="notice-banner notice-error" role="status">{error} Showing the last available data.</div>}

        <section className="stock-hero">
          <div className="stock-identity">
            <span className="eyebrow">Company overview</span>
            <h1>{profile.company_name || symbol}</h1>
            <div className="company-meta">
              <span className="ticker-badge">{profile.exchange || exchange}: {symbol}</span>
              {profile.sector && <span>{profile.sector}</span>}
              {profile.website && (
                <a href={profile.website} target="_blank" rel="noopener noreferrer">
                  Company website <span aria-hidden="true">↗</span>
                </a>
              )}
            </div>
            <p>{profile.summary || 'Company overview is unavailable from the current market-data feed.'}</p>
          </div>
          <div className="quote-card">
            <div className="quote-topline">
              <span>{quoteLabel}</span>
              <span className="market-state">{profile.market_state || 'N/A'}</span>
            </div>
            <strong className="quote-price">{formatPrice(stock.current_price)}</strong>
            <span className={`quote-change ${priceChangeExists ? (change >= 0 ? 'positive' : 'negative') : ''}`}>
              {priceChangeExists
                ? `${change >= 0 ? '+' : ''}${change.toFixed(2)} (${stock.price_change_percent == null ? 'N/A' : `${(Number(stock.price_change_percent) * 100).toFixed(2)}%`})`
                : 'Change unavailable'}
            </span>
            <div className="quote-meta">
              <span>{profile.exchange || exchange} · {stock.market_time || 'Market time unavailable'}</span>
              <span>Updated {stock.value_updated_at || 'Awaiting update'}</span>
              {stock.data_sources?.length > 0 && <span>Source: {stock.data_sources.join(', ')}</span>}
            </div>
            <div className="quote-range">
              <div><span>52-week high</span><strong>{summary.week_high || 'N/A'}</strong></div>
              <div><span>52-week low</span><strong>{summary.week_low || 'N/A'}</strong></div>
            </div>
          </div>
        </section>

        <div className="dashboard-columns">
          <aside className="dashboard-sidebar">
            <EssentialGrid
              title="Price summary"
              items={[
                ["Today's high", summary.today_high],
                ["Today's low", summary.today_low],
                ['52W high', summary.week_high],
                ['52W low', summary.week_low],
              ]}
            />
            <EssentialGrid
              title="Company essentials"
              items={[
                ['Market cap', essentials.market_cap],
                ['Enterprise value', essentials.enterprise_value],
                ['No. of shares', essentials.no_of_shares],
                ['P/E ratio', essentials.pe_ratio],
                ['P/B ratio', essentials.pb_ratio],
                ['Book value', essentials.book_value],
                ['Total cash', essentials.cash],
                ['Promoter stake', essentials.promoter_holding],
                ['Total debt', essentials.debt],
                ['EPS', essentials.eps],
              ]}
            />
          </aside>
          <div className="dashboard-main">
            <StockChart
              symbol={symbol}
              exchange={dashboard?.selected_exchange || exchange}
              initialData={stock.hist_json || []}
              theme={theme}
              onPeriodChange={setActivePeriod}
            />
            <InsightCards insight={dashboard?.insight} unavailable={marketDataUnavailable} />
          </div>
        </div>

        <AnalysisReport
          report={dashboard?.techno_fundamental}
          stock={stock}
          timeframeLabel={dashboard?.timeframe_labels?.[timeframe] || 'Swing trade (2–8 weeks)'}
        />
        <TopSearchedTable stocks={dashboard?.peer_stocks || []} />
      </main>
      <footer className="site-footer">StockSense AI · Indian market dashboard and model-based analysis.</footer>
    </div>
  );
}
