import { lazy, Suspense } from 'react';
import HomePage from './components/HomePage.jsx';
import SiteHeader from './components/SiteHeader.jsx';
import { useTheme } from './useTheme.js';

const CompanyResearchPage = lazy(() => import('./components/CompanyResearchPage.jsx'));
const AccountPage = lazy(() => import('./components/AccountPage.jsx'));
const InstrumentResearchPage = lazy(() => import('./components/InstrumentResearchPage.jsx'));

export default function App() {
  const { theme, toggleTheme } = useTheme();
  const path = window.location.pathname.replace(/\/+$/, '');
  const isResearchPage = ['/company', '/dashboard'].includes(path);
  if (path === '/instrument') {
    return (
      <Suspense fallback={<main><div className="state-card loading-state" role="status">Loading instrument research…</div></main>}>
        <InstrumentResearchPage theme={theme} onToggleTheme={toggleTheme} />
      </Suspense>
    );
  }
  if (path === '/account') {
    return (
      <Suspense fallback={<main><div className="state-card loading-state" role="status">Loading account…</div></main>}>
        <AccountPage theme={theme} onToggleTheme={toggleTheme} />
      </Suspense>
    );
  }
  return isResearchPage
    ? (
      <Suspense fallback={
        <div className="site-shell">
          <SiteHeader activePage="research" theme={theme} onToggleTheme={toggleTheme} />
          <main><div className="state-card loading-state" role="status"><span className="spinner" />Loading company research…</div></main>
        </div>
      }>
        <CompanyResearchPage theme={theme} onToggleTheme={toggleTheme} />
      </Suspense>
    )
    : <HomePage theme={theme} onToggleTheme={toggleTheme} />;
}
