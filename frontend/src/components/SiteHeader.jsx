export default function SiteHeader({ activePage, theme, onToggleTheme }) {
  return (
    <header className="site-header">
      <a className="brand-lockup" href="/" aria-label="StockSense AI home">
        <span className="brand-mark" aria-hidden="true">S</span>
        <span className="brand-copy">
          <strong>StockSense<span>AI</span></strong>
          <small>Indian market intelligence</small>
        </span>
      </a>

      <nav className="primary-nav" aria-label="Main navigation">
        <a className={activePage === 'home' ? 'active' : ''} href="/">Markets</a>
        <a className={activePage === 'dashboard' ? 'active' : ''} href="/dashboard?symbol=RELIANCE&exchange=NSE">
          Stock analysis
        </a>
      </nav>

      <button
        type="button"
        className="theme-toggle"
        onClick={onToggleTheme}
        aria-label={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}
        aria-pressed={theme === 'dark'}
        title={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}
      >
        <span aria-hidden="true">{theme === 'dark' ? '☀' : '☾'}</span>
        <span className="theme-toggle-label">{theme === 'dark' ? 'Light' : 'Dark'} mode</span>
      </button>
    </header>
  );
}
