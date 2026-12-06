import { useEffect, useState } from 'react';
import { formatPrice, getJson } from '../api.js';
import MarketOverview from './MarketOverview.jsx';
import SiteHeader from './SiteHeader.jsx';
import StockSearch from './StockSearch.jsx';

function TrendCard({ stock, exchange }) {
  const change = Number(stock.change);
  const hasChange = Number.isFinite(change);
  const positive = hasChange && change >= 0;
  const statusLabel = {
    partial: 'Partial data',
    stale: 'Cached data',
    unavailable: 'Unavailable',
  }[stock.data_status];
  const params = new URLSearchParams({ symbol: stock.symbol, exchange });

  return (
    <a className="trend-card" href={`/dashboard?${params.toString()}`}>
      <div className="trend-card-heading">
        <span className="trend-symbol">{stock.symbol}</span>
        <span className="sector-chip">{stock.sector || 'N/A'}</span>
      </div>
      <strong className="trend-company">{stock.name || stock.symbol}</strong>
      <div className="trend-card-price">
        <strong>{stock.price === 'N/A' ? 'N/A' : formatPrice(stock.price)}</strong>
        <span className={hasChange ? (positive ? 'positive' : 'negative') : ''}>
          {hasChange ? `${positive && change > 0 ? '+' : ''}${change.toFixed(2)}%` : 'N/A'}
        </span>
      </div>
      <span className="trend-updated">Updated {stock.updated_at || 'Awaiting update'}</span>
      {statusLabel && (
        <span
          className={`trend-status trend-status-${stock.data_status}`}
          title={stock.data_status_message || statusLabel}
        >
          {statusLabel}
        </span>
      )}
    </a>
  );
}

export default function HomePage({ theme, onToggleTheme }) {
  const [exchange, setExchange] = useState('NSE');
  const [trending, setTrending] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    const controller = new AbortController();
    getJson('/api/home', { signal: controller.signal })
      .then((data) => {
        setTrending(Array.isArray(data.trending_stocks) ? data.trending_stocks : []);
        setError('');
      })
      .catch((requestError) => {
        if (requestError.name !== 'AbortError') setError(requestError.message || 'Unable to load trending stocks.');
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (!trending.length) return undefined;
    let active = true;

    async function refreshTrending() {
      const results = await Promise.allSettled(
        trending.map((stock) => getJson('/stock_data', {
          params: { symbol: stock.symbol, period: '1d', exchange },
        })),
      );
      if (!active) return;
      const failures = results.filter((result) => result.status === 'rejected').length;
      setError(failures === results.length
        ? 'Live stock updates are unavailable; showing the last saved quotes.'
        : failures
          ? 'Some live stock updates are unavailable; showing the last saved quotes for those symbols.'
          : '');
      setTrending((current) => current.map((stock, index) => {
        const result = results[index];
        if (result.status !== 'fulfilled') return stock;
        const quote = result.value;
        const change = quote.price_change_percent == null
          ? stock.change
          : (Number(quote.price_change_percent) * 100).toFixed(2);
        return {
          ...stock,
          price: quote.current_price == null ? stock.price : Number(quote.current_price).toFixed(2),
          change,
          updated_at: quote.value_updated_at || stock.updated_at,
          data_status: quote.data_status || stock.data_status,
          data_status_message: quote.data_status_message || stock.data_status_message,
        };
      }));
    }

    const timer = window.setInterval(refreshTrending, 30000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [exchange, trending.length]);

  return (
    <div className="site-shell">
      <SiteHeader activePage="home" theme={theme} onToggleTheme={onToggleTheme} />
      <main className="home-page">
        <section className="hero-panel">
          <div className="hero-copy">
            <span className="eyebrow">Research with a clearer view</span>
            <h1>Make sense of the Indian markets.</h1>
            <p>Explore live market data, price trends, company fundamentals, and model-based insights in one workspace.</p>
            <StockSearch
              exchange={exchange}
              onExchangeChange={setExchange}
              showPreview
            />
            <div className="hero-footnote"><span aria-hidden="true">⌁</span> Search a ticker to open its full stock analysis.</div>
          </div>
          <aside className="hero-aside" aria-label="Platform features">
            <div className="feature-highlight">
              <span className="feature-icon" aria-hidden="true">◫</span>
              <div><strong>Market context</strong><p>Track major Indian indexes and live quote changes.</p></div>
            </div>
            <div className="feature-highlight">
              <span className="feature-icon" aria-hidden="true">✦</span>
              <div><strong>Techno-fundamental research</strong><p>Pair chart signals with the company data that is available.</p></div>
            </div>
            <div className="feature-note">
              <span className="eyebrow">Built for investors</span>
              <strong>From a quick scan to a detailed trade plan.</strong>
              <span>Use the dashboard to explore each time horizon.</span>
            </div>
          </aside>
        </section>

        <MarketOverview />

        <section className="section-block" aria-labelledby="trending-heading">
          <div className="section-heading">
            <div>
              <span className="eyebrow">What investors are exploring</span>
              <h2 id="trending-heading">Top searched stocks</h2>
            </div>
            <span className="muted">{trending.length ? `${trending.length} symbols` : ''}</span>
          </div>
          {loading ? (
            <div className="trend-grid">
              {Array.from({ length: 5 }, (_, index) => <div className="trend-card skeleton" key={index} />)}
            </div>
          ) : error && !trending.length ? (
            <div className="state-card state-error" role="alert">{error}</div>
          ) : trending.length ? (
            <div className="trend-grid">
              {trending.map((stock) => <TrendCard key={stock.symbol} stock={stock} exchange={exchange} />)}
            </div>
          ) : (
            <div className="state-card">No search activity is available yet.</div>
          )}
          {error && trending.length > 0 && <p className="subtle-status" role="status">{error}</p>}
        </section>
      </main>
      <footer className="site-footer">StockSense AI · Indian market dashboard and model-based analysis.</footer>
    </div>
  );
}
