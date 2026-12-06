import { useEffect, useMemo, useRef, useState } from 'react';
import { formatPrice, getJson } from '../api.js';

export default function StockSearch({
  exchange,
  onExchangeChange,
  initialSymbol = '',
  timeframe = 'swing',
  showPreview = false,
  compact = false,
}) {
  const [query, setQuery] = useState(initialSymbol);
  const [symbols, setSymbols] = useState([]);
  const [symbolsLoading, setSymbolsLoading] = useState(true);
  const [symbolsError, setSymbolsError] = useState('');
  const [activeIndex, setActiveIndex] = useState(-1);
  const [preview, setPreview] = useState(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewError, setPreviewError] = useState('');
  const inputRef = useRef(null);
  const previewAbort = useRef(null);

  const normalizedQuery = query.trim().toUpperCase();
  const suggestions = useMemo(() => {
    if (!normalizedQuery) return [];
    return symbols
      .filter((symbol) => symbol.includes(normalizedQuery))
      .slice(0, 8);
  }, [normalizedQuery, symbols]);

  useEffect(() => {
    const controller = new AbortController();
    setSymbolsLoading(true);
    setSymbolsError('');
    getJson('/exchange_symbols', { params: { exchange }, signal: controller.signal })
      .then((data) => setSymbols(Array.isArray(data.symbols) ? data.symbols : []))
      .catch((error) => {
        if (error.name !== 'AbortError') {
          setSymbols([]);
          setSymbolsError('Symbol list is unavailable. You can still enter a ticker manually.');
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setSymbolsLoading(false);
      });
    return () => controller.abort();
  }, [exchange]);

  useEffect(() => {
    if (!showPreview || !normalizedQuery || !symbols.includes(normalizedQuery)) {
      setPreview(null);
      setPreviewError('');
      setPreviewLoading(false);
      return undefined;
    }

    const timer = window.setTimeout(() => {
      previewAbort.current?.abort();
      const controller = new AbortController();
      previewAbort.current = controller;
      setPreviewLoading(true);
      setPreviewError('');
      getJson('/stock_data', {
        params: { symbol: normalizedQuery, period: '1d', exchange },
        signal: controller.signal,
      })
        .then((data) => {
          setPreview(data);
          setPreviewError(
            data.quote_status === 'provider'
              ? ''
              : data.data_status_message || 'Live quote is unavailable right now.',
          );
        })
        .catch((error) => {
          if (error.name !== 'AbortError') {
            setPreview(null);
            setPreviewError(error.message || 'Unable to load a live quote.');
          }
        })
        .finally(() => {
          if (!controller.signal.aborted) setPreviewLoading(false);
        });
    }, 350);

    return () => {
      window.clearTimeout(timer);
      previewAbort.current?.abort();
    };
  }, [exchange, normalizedQuery, showPreview, symbols]);

  function chooseSymbol(symbol) {
    setQuery(symbol);
    setActiveIndex(-1);
    inputRef.current?.focus();
  }

  function handleKeyDown(event) {
    if (event.key === 'ArrowDown' && suggestions.length) {
      event.preventDefault();
      setActiveIndex((index) => (index + 1) % suggestions.length);
    } else if (event.key === 'ArrowUp' && suggestions.length) {
      event.preventDefault();
      setActiveIndex((index) => (index <= 0 ? suggestions.length - 1 : index - 1));
    } else if (event.key === 'Escape') {
      setActiveIndex(-1);
    } else if (event.key === 'Enter' && activeIndex >= 0 && suggestions[activeIndex]) {
      event.preventDefault();
      chooseSymbol(suggestions[activeIndex]);
    }
  }

  return (
    <div className={`stock-search ${compact ? 'stock-search-compact' : ''}`}>
      <form className="search-form" method="get" action="/dashboard">
        <label className="search-input-wrap">
          <span className="sr-only">Search by company ticker</span>
          <span className="search-icon" aria-hidden="true">⌕</span>
          <input
            ref={inputRef}
            id="stock-symbol"
            name="symbol"
            value={query}
            onChange={(event) => {
              setQuery(event.target.value);
              setActiveIndex(-1);
            }}
            onKeyDown={handleKeyDown}
            placeholder="Search a stock (TCS, INFY, RELIANCE...)"
            autoComplete="off"
            required
            role="combobox"
            aria-autocomplete="list"
            aria-expanded={suggestions.length > 0}
            aria-controls="stock-symbol-suggestions"
            aria-activedescendant={activeIndex >= 0 ? `suggestion-${activeIndex}` : undefined}
          />
          {suggestions.length > 0 && (
            <ul id="stock-symbol-suggestions" className="suggestion-list" role="listbox" aria-label="Stock suggestions">
              {suggestions.map((symbol, index) => (
                <li key={symbol} role="presentation">
                  <button
                    id={`suggestion-${index}`}
                    type="button"
                    role="option"
                    aria-selected={index === activeIndex}
                    className={index === activeIndex ? 'suggestion-active' : ''}
                    onMouseDown={(event) => event.preventDefault()}
                    onClick={() => chooseSymbol(symbol)}
                  >
                    <span>{symbol}</span>
                    <span aria-hidden="true">↗</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </label>
        <input type="hidden" name="exchange" value={exchange} />
        <input type="hidden" name="timeframe" value={timeframe} />
        <button className="button-primary search-submit" type="submit">
          Analyze <span aria-hidden="true">→</span>
        </button>
      </form>

      <div className="search-meta-row">
        <fieldset className="exchange-picker">
          <legend>Preferred exchange</legend>
          {['NSE', 'BSE'].map((value) => (
            <label key={value} className={exchange === value ? 'selected' : ''}>
              <input
                type="radio"
                name={compact ? 'dashboard-exchange' : 'home-exchange'}
                value={value}
                checked={exchange === value}
                onChange={() => onExchangeChange(value)}
              />
              <span>{value}</span>
            </label>
          ))}
        </fieldset>
        <p className="symbol-status" aria-live="polite">
          {symbolsLoading ? 'Loading symbols…' : symbolsError || `${symbols.length.toLocaleString()} symbols available`}
        </p>
      </div>

      {showPreview && (previewLoading || preview || previewError) && (
        <section className="quote-preview" aria-live="polite" aria-label="Stock quote preview">
          {previewLoading ? (
            <div className="inline-loading"><span className="spinner" /> Loading quote preview…</div>
          ) : preview ? (
            <>
              <div>
                <span className="eyebrow">
                  {preview.quote_status === 'provider' ? 'Quote preview' : 'Latest available price'}
                </span>
                <strong className="preview-company">{preview.stock_profile?.company_name || preview.symbol}</strong>
                <span className="muted">{preview.symbol} · {preview.stock_profile?.exchange || exchange}</span>
              </div>
              <div className="preview-price">
                <strong>{formatPrice(preview.current_price)}</strong>
                <span className={preview.price_change >= 0 ? 'positive' : 'negative'}>
                  {preview.price_change == null
                    ? 'Change unavailable'
                    : `${preview.price_change >= 0 ? '+' : ''}${Number(preview.price_change).toFixed(2)} (${preview.price_change_percent == null ? 'N/A' : `${(preview.price_change_percent * 100).toFixed(2)}%`})`}
                </span>
              </div>
              {preview.data_status !== 'available' && (
                <small className="preview-data-status" role="status">
                  {preview.data_status_message || 'Some quote data is unavailable.'}
                </small>
              )}
            </>
          ) : (
            <p className="inline-error" role="status">{previewError}</p>
          )}
        </section>
      )}
    </div>
  );
}
