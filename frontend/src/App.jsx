import { lazy, Suspense } from 'react';
import HomePage from './components/HomePage.jsx';
import SiteHeader from './components/SiteHeader.jsx';
import { useTheme } from './useTheme.js';

const CompanyResearchPage = lazy(() => import('./components/CompanyResearchPage.jsx'));

export default function App() {
  const { theme, toggleTheme } = useTheme();
  const isResearchPage = ['/company', '/dashboard'].includes(
    window.location.pathname.replace(/\/+$/, ''),
  );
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
