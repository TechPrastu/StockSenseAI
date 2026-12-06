import { useEffect, useState } from 'react';
import { getJson } from '../api.js';

const INDEX_NAMES = {
  nifty50: 'NIFTY 50',
  banknifty: 'BANK NIFTY',
  finnifty: 'FIN NIFTY',
  sensex: 'SENSEX',
  midcpnifty: 'MIDCP NIFTY',
};

function useMarketIndices() {
  const [indices, setIndices] = useState({});
  const [marketOpen, setMarketOpen] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    let timer;
    let cancelled = false;

    async function refresh() {
      try {
        const data = await getJson('/index_data', { params: { ts: Date.now() } });
        if (cancelled) return;
        setIndices(data.indices || {});
        setMarketOpen(Boolean(data.market_open));
        setError('');
      } catch (requestError) {
        if (!cancelled) setError(requestError.message || 'Unable to load market indexes.');
      } finally {
        if (!cancelled) {
          setLoading(false);
          timer = window.setTimeout(refresh, marketOpen ? 1000 : 30000);
        }
      }
    }

    refresh();
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [marketOpen]);

  return { indices, loading, error };
}

export default function MarketOverview() {
  const { indices, loading, error } = useMarketIndices();
  const entries = Object.entries(indices);

  return (
    <section className="section-block" aria-labelledby="market-heading">
      <div className="section-heading">
        <div>
          <span className="eyebrow">Indian markets</span>
          <h2 id="market-heading">Market pulse</h2>
        </div>
        <span className="live-indicator"><i aria-hidden="true" /> Live data</span>
      </div>

      {loading && entries.length === 0 ? (
        <div className="market-grid" aria-label="Loading market indexes">
          {Array.from({ length: 5 }, (_, index) => <div className="market-card skeleton" key={index} />)}
        </div>
      ) : error && entries.length === 0 ? (
        <div className="state-card state-error" role="alert">{error}</div>
      ) : entries.length ? (
        <div className="market-grid">
          {entries.map(([id, index]) => {
            const positive = Number(index.raw_change) >= 0;
            const hasChange = Number.isFinite(Number(index.raw_change));
            return (
              <article className="market-card" key={id}>
                <div className="market-card-top">
                  <span className="market-name">{INDEX_NAMES[id] || id.toUpperCase()}</span>
                  <span className={`market-arrow ${positive ? 'positive' : 'negative'}`} aria-hidden="true">
                    {hasChange ? (positive ? '↗' : '↘') : '—'}
                  </span>
                </div>
                <strong className="market-value">{index.last || 'N/A'}</strong>
                <span className={`market-change ${hasChange ? (positive ? 'positive' : 'negative') : ''}`}>
                  {index.change || 'N/A'} <span>({index.percent || 'N/A'}%)</span>
                </span>
                <span className="market-updated">{index.updated_at || index.api_time || 'Awaiting update'}</span>
              </article>
            );
          })}
        </div>
      ) : (
        <div className="state-card">No index data is available right now.</div>
      )}
      {error && entries.length > 0 && <p className="subtle-status" role="status">{error} Retrying automatically.</p>}
    </section>
  );
}
