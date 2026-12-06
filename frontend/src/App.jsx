import { lazy, Suspense } from 'react';
import HomePage from './components/HomePage.jsx';
import SiteHeader from './components/SiteHeader.jsx';
import { useTheme } from './useTheme.js';

const StockDashboard = lazy(() => import('./components/StockDashboard.jsx'));

export default function App() {
  const { theme, toggleTheme } = useTheme();
  const isDashboard = window.location.pathname.replace(/\/+$/, '') === '/dashboard';
  return isDashboard
    ? (
      <Suspense fallback={
        <div className="site-shell">
          <SiteHeader activePage="dashboard" theme={theme} onToggleTheme={toggleTheme} />
          <main><div className="state-card loading-state" role="status"><span className="spinner" />Loading stock analysis…</div></main>
        </div>
      }>
        <StockDashboard theme={theme} onToggleTheme={toggleTheme} />
      </Suspense>
    )
    : <HomePage theme={theme} onToggleTheme={toggleTheme} />;
}
