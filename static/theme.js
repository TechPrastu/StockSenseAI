(() => {
    const themeStorageKey = 'theme';
    const isTheme = (value) => value === 'light' || value === 'dark';

    function syncThemeControls(theme) {
        const isDark = theme === 'dark';
        document.querySelectorAll('.theme-toggle').forEach((button) => {
            const nextTheme = isDark ? 'light' : 'dark';
            button.textContent = isDark ? '☀️' : '🌙';
            button.setAttribute('aria-label', `${theme} theme`);
            button.setAttribute('title', `Switch to ${nextTheme} theme`);
            button.setAttribute('aria-pressed', String(isDark));
        });
    }

    function applyTheme(theme, persist = false) {
        const activeTheme = theme === 'dark' ? 'dark' : 'light';
        document.body.classList.remove('light', 'dark');
        document.body.classList.add(activeTheme);

        if (persist) {
            localStorage.setItem(themeStorageKey, activeTheme);
        }

        syncThemeControls(activeTheme);
        document.dispatchEvent(new CustomEvent('themechange', { detail: { theme: activeTheme } }));
    }

    const savedTheme = localStorage.getItem(themeStorageKey);
    const initialTheme = isTheme(savedTheme)
        ? savedTheme
        : document.body.classList.contains('dark') ? 'dark' : 'light';
    applyTheme(initialTheme);

    window.toggleTheme = () => {
        const nextTheme = document.body.classList.contains('dark') ? 'light' : 'dark';
        const changeTheme = () => applyTheme(nextTheme, true);

        if (document.startViewTransition && !window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
            document.startViewTransition(changeTheme);
        } else {
            changeTheme();
        }
    };

    document.addEventListener('DOMContentLoaded', () => {
        syncThemeControls(document.body.classList.contains('dark') ? 'dark' : 'light');
    });

    window.addEventListener('storage', (event) => {
        if (event.key === themeStorageKey && isTheme(event.newValue)) {
            applyTheme(event.newValue);
        }
    });
})();
