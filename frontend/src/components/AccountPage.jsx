import { useCallback, useEffect, useState } from 'react';
import { getJson, sendJson } from '../api.js';
import SiteHeader from './SiteHeader.jsx';

const EMPTY_HOLDING = {
  instrument_type: 'stock',
  identifier: '',
  name: '',
  quantity: '',
  average_price: '',
};

const EMPTY_INSTRUMENT = { instrument_type: 'stock', identifier: '', name: '' };

function researchLink(instrument) {
  if (instrument.instrument_type === 'stock') {
    return `/company?symbol=${encodeURIComponent(instrument.identifier)}&exchange=NSE`;
  }
  const params = new URLSearchParams({
    instrument_type: instrument.instrument_type,
    identifier: instrument.identifier,
    name: instrument.name,
  });
  return `/instrument?${params.toString()}`;
}

export default function AccountPage({ theme, onToggleTheme }) {
  const [user, setUser] = useState(null);
  const [csrfToken, setCsrfToken] = useState('');
  const [authMode, setAuthMode] = useState('login');
  const [authForm, setAuthForm] = useState({ username: '', password: '', mobile_number: '' });
  const [portfolios, setPortfolios] = useState([]);
  const [selectedPortfolio, setSelectedPortfolio] = useState(null);
  const [holdings, setHoldings] = useState([]);
  const [watchlist, setWatchlist] = useState([]);
  const [portfolioName, setPortfolioName] = useState('');
  const [renameValue, setRenameValue] = useState('');
  const [holdingForm, setHoldingForm] = useState(EMPTY_HOLDING);
  const [watchForm, setWatchForm] = useState(EMPTY_INSTRUMENT);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [loading, setLoading] = useState(true);

  const refreshPrivateData = useCallback(async (activeUser) => {
    if (!activeUser) {
      setPortfolios([]);
      setSelectedPortfolio(null);
      setHoldings([]);
      setWatchlist([]);
      return;
    }
    const [portfolioData, watchlistData] = await Promise.all([
      getJson('/api/account/portfolios'),
      getJson('/api/account/watchlist'),
    ]);
    setPortfolios(portfolioData.portfolios);
    setWatchlist(watchlistData.items);
    setSelectedPortfolio((current) => (
      portfolioData.portfolios.find((portfolio) => portfolio.id === current)
        ? current
        : portfolioData.portfolios[0]?.id ?? null
    ));
  }, []);

  useEffect(() => {
    let active = true;
    async function initialize() {
      try {
        const csrf = await getJson('/api/auth/csrf');
        const account = await getJson('/api/auth/me');
        if (!active) return;
        setCsrfToken(csrf.csrf_token);
        setUser(account.user);
        await refreshPrivateData(account.user);
      } catch (requestError) {
        if (active) setError(requestError.message);
      } finally {
        if (active) setLoading(false);
      }
    }
    initialize();
    return () => { active = false; };
  }, [refreshPrivateData]);

  useEffect(() => {
    if (!user || selectedPortfolio === null) {
      setHoldings([]);
      return undefined;
    }
    let active = true;
    getJson(`/api/account/portfolios/${selectedPortfolio}/holdings`)
      .then((data) => { if (active) setHoldings(data.holdings); })
      .catch((requestError) => { if (active) setError(requestError.message); });
    return () => { active = false; };
  }, [selectedPortfolio, user]);

  async function refreshCsrf() {
    const data = await getJson('/api/auth/csrf');
    setCsrfToken(data.csrf_token);
    return data.csrf_token;
  }

  async function handleAuthSubmit(event) {
    event.preventDefault();
    setError('');
    setNotice('');
    try {
      const path = authMode === 'register' ? '/api/auth/register' : '/api/auth/login';
      const payload = {
        username: authForm.username,
        password: authForm.password,
      };
      if (authMode === 'register' && authForm.mobile_number) {
        payload.mobile_number = authForm.mobile_number;
      }
      const data = await sendJson(path, { body: payload, csrfToken });
      setUser(data.user);
      setAuthForm({ username: '', password: '', mobile_number: '' });
      await refreshCsrf();
      await refreshPrivateData(data.user);
      setNotice(authMode === 'register' ? 'Account created.' : 'Signed in.');
    } catch (requestError) {
      setError(requestError.message);
    }
  }

  async function handleLogout() {
    setError('');
    try {
      await sendJson('/api/auth/logout', { csrfToken });
      setUser(null);
      setNotice('Signed out.');
      await refreshCsrf();
    } catch (requestError) {
      setError(requestError.message);
    }
  }

  async function createPortfolio(event) {
    event.preventDefault();
    setError('');
    try {
      const data = await sendJson('/api/account/portfolios', {
        body: { name: portfolioName },
        csrfToken,
      });
      setPortfolios((current) => [...current, data.portfolio]);
      setSelectedPortfolio(data.portfolio.id);
      setRenameValue(data.portfolio.name);
      setPortfolioName('');
    } catch (requestError) {
      setError(requestError.message);
    }
  }

  async function renamePortfolio(event) {
    event.preventDefault();
    if (selectedPortfolio === null) return;
    setError('');
    try {
      const data = await sendJson(`/api/account/portfolios/${selectedPortfolio}`, {
        method: 'PATCH',
        body: { name: renameValue },
        csrfToken,
      });
      setPortfolios((current) => current.map((portfolio) => (
        portfolio.id === selectedPortfolio ? data.portfolio : portfolio
      )));
      setNotice('Portfolio renamed.');
    } catch (requestError) {
      setError(requestError.message);
    }
  }

  async function deletePortfolio() {
    if (selectedPortfolio === null) return;
    setError('');
    try {
      await sendJson(`/api/account/portfolios/${selectedPortfolio}`, {
        method: 'DELETE',
        csrfToken,
      });
      const remaining = portfolios.filter((portfolio) => portfolio.id !== selectedPortfolio);
      setPortfolios(remaining);
      setSelectedPortfolio(remaining[0]?.id ?? null);
      setNotice('Portfolio deleted.');
    } catch (requestError) {
      setError(requestError.message);
    }
  }

  async function addHolding(event) {
    event.preventDefault();
    if (selectedPortfolio === null) return;
    setError('');
    try {
      const body = {
        ...holdingForm,
        quantity: holdingForm.quantity,
        average_price: holdingForm.average_price || null,
      };
      const data = await sendJson(`/api/account/portfolios/${selectedPortfolio}/holdings`, {
        body,
        csrfToken,
      });
      setHoldings((current) => [...current, data.holding]);
      setHoldingForm(EMPTY_HOLDING);
    } catch (requestError) {
      setError(requestError.message);
    }
  }

  async function removeHolding(holdingId) {
    try {
      await sendJson(`/api/account/portfolios/${selectedPortfolio}/holdings/${holdingId}`, {
        method: 'DELETE',
        csrfToken,
      });
      setHoldings((current) => current.filter((holding) => holding.id !== holdingId));
    } catch (requestError) {
      setError(requestError.message);
    }
  }

  async function addWatchlistItem(event) {
    event.preventDefault();
    setError('');
    try {
      const data = await sendJson('/api/account/watchlist', { body: watchForm, csrfToken });
      setWatchlist((current) => [...current, data.item]);
      setWatchForm(EMPTY_INSTRUMENT);
    } catch (requestError) {
      setError(requestError.message);
    }
  }

  async function removeWatchlistItem(itemId) {
    try {
      await sendJson(`/api/account/watchlist/${itemId}`, { method: 'DELETE', csrfToken });
      setWatchlist((current) => current.filter((item) => item.id !== itemId));
    } catch (requestError) {
      setError(requestError.message);
    }
  }

  function updateForm(setter, field, value) {
    setter((current) => ({ ...current, [field]: value }));
  }

  return (
    <div className="site-shell">
      <SiteHeader activePage="account" theme={theme} onToggleTheme={onToggleTheme} />
      <main className="account-page">
        <section className="account-heading">
          <div>
            <span className="eyebrow">Private workspace</span>
            <h1>My account</h1>
            <p>Manage your personal watchlist, portfolios, and holdings.</p>
          </div>
          {user && (
            <div className="account-session">
              <span>Signed in as <strong>{user.username}</strong></span>
              <button type="button" className="secondary-button" onClick={handleLogout}>Sign out</button>
            </div>
          )}
        </section>

        {error && <div className="state-card state-error" role="alert">{error}</div>}
        {notice && <div className="state-card account-notice" role="status">{notice}</div>}
        {loading ? (
          <div className="state-card loading-state" role="status">Loading account…</div>
        ) : !user ? (
          <section className="account-card auth-card">
            <div className="section-heading">
              <div>
                <span className="eyebrow">{authMode === 'register' ? 'New account' : 'Welcome back'}</span>
                <h2>{authMode === 'register' ? 'Create your account' : 'Sign in'}</h2>
              </div>
              <button
                type="button"
                className="text-button"
                onClick={() => { setAuthMode(authMode === 'login' ? 'register' : 'login'); setError(''); }}
              >
                {authMode === 'register' ? 'Already registered? Sign in' : 'Create an account'}
              </button>
            </div>
            <form className="account-form auth-form" onSubmit={handleAuthSubmit}>
              <label>
                Username
                <input
                  autoComplete="username"
                  minLength="3"
                  maxLength="40"
                  required
                  value={authForm.username}
                  onChange={(event) => updateForm(setAuthForm, 'username', event.target.value)}
                />
              </label>
              <label>
                Password
                <input
                  autoComplete={authMode === 'register' ? 'new-password' : 'current-password'}
                  minLength="12"
                  maxLength="128"
                  required
                  type="password"
                  value={authForm.password}
                  onChange={(event) => updateForm(setAuthForm, 'password', event.target.value)}
                />
                {authMode === 'register' && <small>Use at least 12 characters.</small>}
              </label>
              {authMode === 'register' && (
                <label>
                  Mobile number <span className="muted">(optional, not verified or used for sign-in)</span>
                  <input
                    autoComplete="tel"
                    maxLength="16"
                    value={authForm.mobile_number}
                    onChange={(event) => updateForm(setAuthForm, 'mobile_number', event.target.value)}
                  />
                </label>
              )}
              <button className="primary-button" type="submit">
                {authMode === 'register' ? 'Create account' : 'Sign in'}
              </button>
            </form>
          </section>
        ) : (
          <>
            <div className="account-grid">
              <section className="account-card">
                <div className="section-heading">
                  <div><span className="eyebrow">Your accounts</span><h2>Portfolios</h2></div>
                </div>
                <form className="inline-form" onSubmit={createPortfolio}>
                  <label className="sr-only" htmlFor="new-portfolio-name">New portfolio name</label>
                  <input
                    id="new-portfolio-name"
                    maxLength="80"
                    placeholder="e.g. Long-term"
                    required
                    value={portfolioName}
                    onChange={(event) => setPortfolioName(event.target.value)}
                  />
                  <button className="primary-button" type="submit">Add portfolio</button>
                </form>
                {portfolios.length ? (
                  <div className="portfolio-list">
                    {portfolios.map((portfolio) => (
                      <button
                        type="button"
                        key={portfolio.id}
                        className={`portfolio-option ${selectedPortfolio === portfolio.id ? 'selected' : ''}`}
                        onClick={() => { setSelectedPortfolio(portfolio.id); setRenameValue(portfolio.name); }}
                      >
                        {portfolio.name}
                      </button>
                    ))}
                  </div>
                ) : <p className="muted">Create a portfolio to add holdings.</p>}
                {selectedPortfolio !== null && (
                  <div className="portfolio-actions">
                    <form className="inline-form" onSubmit={renamePortfolio}>
                      <label className="sr-only" htmlFor="rename-portfolio">Rename selected portfolio</label>
                      <input
                        id="rename-portfolio"
                        maxLength="80"
                        required
                        value={renameValue}
                        onChange={(event) => setRenameValue(event.target.value)}
                      />
                      <button className="secondary-button" type="submit">Rename</button>
                    </form>
                    <button className="danger-button" type="button" onClick={deletePortfolio}>Delete portfolio</button>
                  </div>
                )}
              </section>

              <section className="account-card">
                <div className="section-heading">
                  <div><span className="eyebrow">Independent from holdings</span><h2>Watchlist</h2></div>
                  <span className="muted">{watchlist.length} items</span>
                </div>
                <form className="account-form compact-form" onSubmit={addWatchlistItem}>
                  <label>
                    Instrument type
                    <select
                      value={watchForm.instrument_type}
                      onChange={(event) => updateForm(setWatchForm, 'instrument_type', event.target.value)}
                    >
                      <option value="stock">Stock</option><option value="etf">ETF</option><option value="mutual_fund">Mutual fund</option>
                    </select>
                  </label>
                  <label>Identifier
                    <input maxLength="80" required value={watchForm.identifier} onChange={(event) => updateForm(setWatchForm, 'identifier', event.target.value)} />
                  </label>
                  <label>Instrument name
                    <input maxLength="120" required value={watchForm.name} onChange={(event) => updateForm(setWatchForm, 'name', event.target.value)} />
                  </label>
                  <button className="primary-button" type="submit">Add to watchlist</button>
                </form>
                <ul className="account-items">
                  {watchlist.map((item) => (
                    <li key={item.id}>
                      <a href={researchLink(item)}>
                        <strong>{item.name}</strong><span>{item.instrument_type.replace('_', ' ')} · {item.identifier}</span>
                      </a>
                      <button className="text-button" type="button" onClick={() => removeWatchlistItem(item.id)}>Remove</button>
                    </li>
                  ))}
                  {!watchlist.length && <li className="muted">Your watchlist is empty.</li>}
                </ul>
              </section>
            </div>

            <section className="account-card holdings-card">
              <div className="section-heading">
                <div><span className="eyebrow">Selected portfolio</span><h2>Holdings</h2></div>
                <span className="muted">{holdings.length} instruments</span>
              </div>
              {selectedPortfolio === null ? (
                <p className="muted">Create or select a portfolio to manage holdings.</p>
              ) : (
                <>
                  <form className="account-form holding-form" onSubmit={addHolding}>
                    <label>Instrument type
                      <select value={holdingForm.instrument_type} onChange={(event) => updateForm(setHoldingForm, 'instrument_type', event.target.value)}>
                        <option value="stock">Stock</option><option value="etf">ETF</option><option value="mutual_fund">Mutual fund</option>
                      </select>
                    </label>
                    <label>Identifier
                      <input maxLength="80" required value={holdingForm.identifier} onChange={(event) => updateForm(setHoldingForm, 'identifier', event.target.value)} />
                    </label>
                    <label>Instrument name
                      <input maxLength="120" required value={holdingForm.name} onChange={(event) => updateForm(setHoldingForm, 'name', event.target.value)} />
                    </label>
                    <label>Units / quantity
                      <input inputMode="decimal" required type="number" min="0.000001" step="0.000001" value={holdingForm.quantity} onChange={(event) => updateForm(setHoldingForm, 'quantity', event.target.value)} />
                    </label>
                    <label>Average cost per unit <span className="muted">(optional)</span>
                      <input inputMode="decimal" type="number" min="0" step="0.000001" value={holdingForm.average_price} onChange={(event) => updateForm(setHoldingForm, 'average_price', event.target.value)} />
                    </label>
                    <button className="primary-button" type="submit">Add holding</button>
                  </form>
                  <div className="holdings-table-wrap">
                    <table className="holdings-table">
                      <thead><tr><th>Instrument</th><th>Type</th><th>Identifier</th><th>Units</th><th>Avg. cost</th><th /></tr></thead>
                      <tbody>
                        {holdings.map((holding) => (
                          <tr key={holding.id}>
                            <td><a className="company-research-link" href={researchLink(holding)}>{holding.name}</a></td>
                            <td>{holding.instrument_type.replace('_', ' ')}</td>
                            <td>{holding.identifier}</td>
                            <td>{holding.quantity}</td>
                            <td>{holding.average_price === null ? 'Unavailable' : `₹${holding.average_price}`}</td>
                            <td><button className="text-button" type="button" onClick={() => removeHolding(holding.id)}>Remove</button></td>
                          </tr>
                        ))}
                        {!holdings.length && <tr><td colSpan="6" className="muted">No holdings in this portfolio yet.</td></tr>}
                      </tbody>
                    </table>
                  </div>
                </>
              )}
            </section>
            <aside className="account-note">
              <strong>CAS imports are not enabled.</strong> PDF statements vary by depository and export version;
              import will remain unavailable until a synthetic representative PDF fixture can validate a specific parser.
              No statement is uploaded or retained by this MVP.
            </aside>
          </>
        )}
      </main>
    </div>
  );
}
