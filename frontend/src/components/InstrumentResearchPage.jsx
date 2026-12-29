import SiteHeader from './SiteHeader.jsx';

const LABELS = {
  etf: 'Exchange-traded fund',
  mutual_fund: 'Mutual fund',
};

export default function InstrumentResearchPage({ theme, onToggleTheme }) {
  const params = new URLSearchParams(window.location.search);
  const instrumentType = params.get('instrument_type');
  const identifier = params.get('identifier') || '';
  const name = params.get('name') || identifier;
  const supportedType = Object.hasOwn(LABELS, instrumentType);

  return (
    <div className="site-shell">
      <SiteHeader activePage="research" theme={theme} onToggleTheme={onToggleTheme} />
      <main className="account-page">
        <section className="account-heading">
          <div>
            <span className="eyebrow">{supportedType ? LABELS[instrumentType] : 'Instrument research'}</span>
            <h1>{name || 'Instrument'}</h1>
            {identifier && <p>Identifier: {identifier}</p>}
          </div>
        </section>
        <section className="account-card">
          <span className="eyebrow">Data availability</span>
          <h2>Reliable research data is unavailable</h2>
          <p>
            The configured providers do not currently supply validated {supportedType ? LABELS[instrumentType].toLowerCase() : 'instrument'} history for this instrument.
            No price, NAV, chart, return, or technical indicator is calculated or inferred.
          </p>
          <p className="muted">Source: not configured · Freshness: unavailable</p>
          <p className="company-disclaimer">
            This page is informational, not personalized financial advice. Data availability depends
            on the supported providers and identifiers.
          </p>
          {instrumentType === 'stock' && identifier && (
            <a className="company-research-link" href={`/company?symbol=${encodeURIComponent(identifier)}&exchange=NSE`}>
              Open stock research
            </a>
          )}
          {!supportedType && instrumentType !== 'stock' && (
            <a className="company-research-link" href="/account">Return to account</a>
          )}
        </section>
      </main>
    </div>
  );
}
