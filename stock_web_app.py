from flask import Flask, render_template, request, jsonify, send_from_directory
from datetime import datetime, time, timezone, timedelta
import copy
import importlib.metadata
import logging
import platform
import threading
import time as time_module
import json
from pathlib import Path
import os
from urllib.parse import urlsplit

app = Flask(__name__)
app.logger.setLevel(logging.INFO)
_nse = None
_stock_predictor = None
_logger = None
_recent_searches = []  # Store recent search history
_nse_exchange_calendar = None
_index_cache_lock = threading.Lock()
_index_refresh_lock = threading.Lock()
_index_cache_updated_monotonic = None
_index_cache = {
    'market_open': False,
    'indices': {},
    'server_time': ''
}
_index_updater_thread = None
_stock_cache_lock = threading.Lock()
_stock_cache = {}
_stock_cache_fetched_at = {}
_stock_cache_refresh_locks = {}
STOCK_CACHE_TTL_SECONDS = 60
STOCK_FAILURE_CACHE_TTL_SECONDS = 300
INDEX_OPEN_REFRESH_SECONDS = 30
INDEX_CLOSED_REFRESH_SECONDS = 300
_search_store_lock = threading.Lock()
_search_store = None
_exchange_symbol_cache_lock = threading.Lock()
_exchange_symbol_cache = {}
RENDER_REGION_COUNTRY_CODES = {
    'oregon': 'US',
    'ohio': 'US',
    'virginia': 'US',
    'frankfurt': 'DE',
    'singapore': 'SG'
}


def get_runtime_diagnostics():
    region = os.environ.get('APP_DEPLOY_REGION', '').strip().lower()
    configured_country = os.environ.get('APP_COUNTRY_CODE', '').strip().upper()
    country_code = (
        configured_country
        if len(configured_country) == 2 and configured_country.isalpha()
        else RENDER_REGION_COUNTRY_CODES.get(region, 'unknown')
    )
    country_source = (
        'configured'
        if len(configured_country) == 2 and configured_country.isalpha()
        else 'region_mapping' if country_code != 'unknown' else 'not_configured'
    )
    provider_versions = {}
    for package in ('yfinance', 'yahooquery', 'nsetools', 'requests'):
        try:
            provider_versions[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            provider_versions[package] = 'not-installed'

    return {
        'platform': 'render' if os.environ.get('RENDER', '').lower() == 'true' else 'local',
        'region': region or 'unknown',
        'country_code': country_code,
        'country_source': country_source,
        'service': os.environ.get('RENDER_SERVICE_NAME', 'unknown'),
        'hostname': os.environ.get('RENDER_EXTERNAL_HOSTNAME', 'unknown'),
        'python': platform.python_version(),
        'os': platform.system(),
        'timezone': datetime.now().astimezone().tzname() or 'unknown',
        'outbound_proxy_configured': any(
            os.environ.get(key) for key in ('HTTPS_PROXY', 'HTTP_PROXY', 'ALL_PROXY')
        ),
        'provider_versions': provider_versions
    }


def log_runtime_diagnostics():
    details = get_runtime_diagnostics()
    versions = ','.join(
        f'{package}:{version}'
        for package, version in details['provider_versions'].items()
    )
    app.logger.info(
        'runtime platform=%s service=%s hostname=%s region=%s country_code=%s '
        'country_source=%s python=%s os=%s timezone=%s outbound_proxy_configured=%s '
        'providers=%s',
        details['platform'],
        details['service'],
        details['hostname'],
        details['region'],
        details['country_code'],
        details['country_source'],
        details['python'],
        details['os'],
        details['timezone'],
        details['outbound_proxy_configured'],
        versions
    )


def _install_nse_fetch_logging(nse_client):
    provider_session = getattr(nse_client, 'session', None)
    original_fetch = getattr(provider_session, 'fetch', None)
    if not callable(original_fetch) or getattr(
        provider_session,
        '_stocksenseai_fetch_logging_installed',
        False
    ):
        return

    def logged_fetch(url):
        started_at = time_module.monotonic()
        parsed_url = urlsplit(str(url))
        host = parsed_url.hostname or 'unknown'
        path = parsed_url.path or '/'
        try:
            response = original_fetch(url)
        except Exception as exc:
            app.logger.warning(
                'market_data provider=nse operation=http_fetch outcome=error host=%s path=%s '
                'error_type=%s elapsed_ms=%d message=%s',
                host,
                path,
                type(exc).__name__,
                round((time_module.monotonic() - started_at) * 1000),
                str(exc).replace('\n', ' ')[:160]
            )
            raise

        status_code = getattr(response, 'status_code', 'unknown')
        headers = getattr(response, 'headers', {}) or {}
        content_type = headers.get('Content-Type', 'unknown')
        content = getattr(response, 'content', b'')
        response_bytes = len(content) if isinstance(content, (bytes, str)) else 'unknown'
        outcome = 'error' if isinstance(status_code, int) and status_code >= 400 else 'response'
        log_method = app.logger.warning if outcome == 'error' else app.logger.info
        log_method(
            'market_data provider=nse operation=http_fetch outcome=%s host=%s path=%s '
            'http_status=%s content_type=%s response_bytes=%s elapsed_ms=%d',
            outcome,
            host,
            path,
            status_code,
            str(content_type).replace('\n', ' ')[:80],
            response_bytes,
            round((time_module.monotonic() - started_at) * 1000)
        )
        return response

    provider_session.fetch = logged_fetch
    provider_session._stocksenseai_fetch_logging_installed = True


log_runtime_diagnostics()

TOP_SEARCHED_FILE = Path(__file__).resolve().parent / 'data' / 'top_searched_stocks.json'
FRONTEND_DIST = Path(__file__).resolve().parent / 'frontend' / 'dist'
TIMEFRAME_LABELS = {
    'swing': 'Swing trade (2–8 weeks)',
    'medium': 'Medium-term (6–18 months)',
    'long': 'Long-term (3+ years)'
}
DEFAULT_TRENDING_STOCKS = ['RELIANCE', 'TCS', 'INFY', 'HDFC', 'BAJAJFINSV']
DEFAULT_STOCK_SYMBOLS = ['RELIANCE', 'TCS', 'INFY', 'HDFC', 'BAJAJFINSV', 'HINDUNILVR', 'LT', 'ASIANPAINT', 'AXISBANK', 'HCLTECH', 'ONGC', 'CDSL', 'WIPRO', 'MARUTI', 'BHARTIARTL', 'SBIN', 'ICICIBANK', 'KOTAKBANK', 'SUNPHARMA', 'TECHM', 'POWERGRID', 'JSWSTEEL', 'ADANIGREEN', 'TATASTEEL', 'GRASIM', 'BPCL', 'IOCL', 'APOLLOHOSP', 'DRREDDY']
DEFAULT_BSE_SYMBOLS = ['RELIANCE', 'TCS', 'INFY', 'HDFC', 'SBIN', 'ICICIBANK', 'KOTAKBANK', 'AXISBANK', 'HDFCBANK', 'ITC', 'LT', 'MARUTI', 'BAJAJFINSV', 'BHARTIARTL', 'TATASTEEL', 'SUNPHARMA', 'TECHM', 'POWERGRID', 'JSWSTEEL']
STOCK_BASE_METADATA = {
    'RELIANCE': {'name': 'Reliance', 'sector': 'Energy'},
    'TCS': {'name': 'Tata Consultancy', 'sector': 'IT'},
    'INFY': {'name': 'Infosys', 'sector': 'IT'},
    'HDFC': {'name': 'HDFC Bank', 'sector': 'Banking'},
    'BAJAJFINSV': {'name': 'Bajaj Finance', 'sector': 'Finance'},
    'HINDUNILVR': {'name': 'HUL', 'sector': 'FMCG'},
    'LT': {'name': 'Larsen & Toubro', 'sector': 'Engineering'},
    'ASIANPAINT': {'name': 'Asian Paints', 'sector': 'Chemicals'},
    'AXISBANK': {'name': 'Axis Bank', 'sector': 'Banking'},
    'HCLTECH': {'name': 'HCL Tech', 'sector': 'IT'},
    'ONGC': {'name': 'ONGC', 'sector': 'Energy'},
    'CDSL': {'name': 'CDSL', 'sector': 'Financial Services'},
    'BSE': {'name': 'BSE Limited', 'sector': 'Financial Services'},
    'NSE': {'name': 'National Stock Exchange of India Limited', 'sector': 'Financial Services'},
    'WIPRO': {'name': 'Wipro', 'sector': 'IT'},
    'ICICIBANK': {'name': 'ICICI Bank', 'sector': 'Banking'},
    'SBIN': {'name': 'State Bank of India', 'sector': 'Banking'}
}


def _run_yf_call(callable_obj, *args, **kwargs):
    """Run yfinance calls without changing process-global streams."""
    return callable_obj(*args, **kwargs)

def get_logger():
    global _logger
    if _logger is None:
        from ai.logger import StockSenseAILogger
        _logger = StockSenseAILogger.get_logger(__name__)
    return _logger

def get_nse():
    global _nse
    if _nse is None:
        from nsetools import Nse
        _nse = Nse()
        _install_nse_fetch_logging(_nse)
    return _nse

def get_stock_predictor():
    global _stock_predictor
    if _stock_predictor is None:
        from ai.predictor import StockPredictor
        _stock_predictor = StockPredictor()
    return _stock_predictor

def add_recent_search(symbol):
    """Add a symbol to recent searches, keeping only unique entries."""
    symbol_upper = _normalize_symbol(symbol)
    if not symbol_upper:
        return

    if symbol_upper in _recent_searches:
        _recent_searches.remove(symbol_upper)
    _recent_searches.insert(0, symbol_upper)
    # Keep only the most recent 10 searches
    _recent_searches[:] = _recent_searches[:10]
    _record_search(symbol_upper)


def _ensure_search_store_loaded():
    global _search_store
    with _search_store_lock:
        if _search_store is not None:
            return

        loaded = {}
        try:
            if TOP_SEARCHED_FILE.exists():
                data = json.loads(TOP_SEARCHED_FILE.read_text(encoding='utf-8'))
                if isinstance(data, dict):
                    loaded = {str(k).upper(): v for k, v in data.items() if isinstance(v, dict)}
        except Exception:
            loaded = {}

        _search_store = loaded


def _persist_search_store_locked():
    TOP_SEARCHED_FILE.parent.mkdir(parents=True, exist_ok=True)
    TOP_SEARCHED_FILE.write_text(json.dumps(_search_store, indent=2), encoding='utf-8')


def _record_search(symbol):
    symbol_upper = _normalize_symbol(symbol)
    if not symbol_upper:
        return

    _ensure_search_store_loaded()
    with _search_store_lock:
        entry = _search_store.get(symbol_upper, {})
        entry['count'] = int(entry.get('count', 0)) + 1
        entry['last_searched_at'] = _current_ist_time_str()
        if 'fallback' not in entry:
            entry['fallback'] = {
                'name': STOCK_BASE_METADATA.get(symbol_upper, {}).get('name', symbol_upper),
                'sector': STOCK_BASE_METADATA.get(symbol_upper, {}).get('sector', 'N/A'),
                'price': 'N/A',
                'change': '0.00',
                'updated_at': '--'
            }
        _search_store[symbol_upper] = entry
        _persist_search_store_locked()


def _update_fallback_snapshot(symbol, stock_info):
    symbol_upper = _normalize_symbol(symbol)
    if not symbol_upper:
        return

    _ensure_search_store_loaded()
    with _search_store_lock:
        entry = _search_store.get(symbol_upper, {})
        entry['fallback'] = {
            'name': stock_info.get('name', STOCK_BASE_METADATA.get(symbol_upper, {}).get('name', symbol_upper)),
            'sector': stock_info.get('sector', STOCK_BASE_METADATA.get(symbol_upper, {}).get('sector', 'N/A')),
            'price': stock_info.get('price', 'N/A'),
            'change': stock_info.get('change', '0.00'),
            'updated_at': stock_info.get('updated_at', '--')
        }
        entry['last_updated_at'] = _current_ist_time_str()
        entry['count'] = int(entry.get('count', 0))
        _search_store[symbol_upper] = entry
        _persist_search_store_locked()


def get_top_searched_symbols(limit=5):
    _ensure_search_store_loaded()
    with _search_store_lock:
        ranked = sorted(
            _search_store.items(),
            key=lambda item: (-int(item[1].get('count', 0)), item[0])
        )
        symbols = [symbol for symbol, _ in ranked[:limit]]

    if symbols:
        return symbols
    return DEFAULT_TRENDING_STOCKS[:limit]


def _build_dynamic_fallback_data(symbols):
    _ensure_search_store_loaded()
    fallback = {}
    with _search_store_lock:
        for symbol in symbols:
            symbol_upper = _normalize_symbol(symbol)
            entry = _search_store.get(symbol_upper, {})
            entry_fallback = entry.get('fallback', {}) if isinstance(entry.get('fallback', {}), dict) else {}
            base_meta = STOCK_BASE_METADATA.get(symbol_upper, {})
            fallback[symbol_upper] = {
                'name': _canonical_company_name(
                    symbol_upper,
                    entry_fallback.get('name', base_meta.get('name'))
                ),
                'sector': base_meta.get('sector') if symbol_upper == 'NSE' else entry_fallback.get('sector', base_meta.get('sector', 'N/A')),
                'price': entry_fallback.get('price', 'N/A'),
                'change': entry_fallback.get('change', '0.00'),
                'updated_at': entry_fallback.get('updated_at', '--'),
                'data_status': (
                    'stale'
                    if _safe_float(entry_fallback.get('price')) is not None
                    else 'unavailable'
                ),
                'data_status_message': (
                    'Showing the last saved market snapshot.'
                    if _safe_float(entry_fallback.get('price')) is not None
                    else 'No market price is currently available.'
                )
            }
    return fallback

def format_inr(value):
    if value is None:
        return 'N/A'
    try:
        return f"₹ {value:,.2f}"
    except Exception:
        return str(value)


def format_inr_crore(value):
    if value is None:
        return 'N/A'
    try:
        return f"₹ {value / 1e7:,.2f} Cr."
    except Exception:
        return str(value)


def format_percent(value, scale=True):
    if value is None:
        return 'N/A'
    try:
        if scale:
            return f"{value * 100:.2f} %"
        return f"{value:.2f} %"
    except Exception:
        return str(value)


def safe_value(value, default='N/A'):
    return default if value is None else value


def _safe_float(value):
    try:
        if value is None or str(value).strip() in {'', 'N/A', 'nan', 'None'}:
            return None
        return float(str(value).replace(',', '').replace('₹', '').strip())
    except (TypeError, ValueError):
        return None


def _calculate_rsi(closes, period=14):
    if len(closes) <= period:
        return None
    gains = []
    losses = []
    for index in range(1, len(closes)):
        change = closes[index] - closes[index - 1]
        gains.append(max(change, 0))
        losses.append(max(-change, 0))
    if len(gains) < period:
        return None
    average_gain = sum(gains[-period:]) / period
    average_loss = sum(losses[-period:]) / period
    if average_loss == 0:
        return 100.0
    relative_strength = average_gain / average_loss
    return 100 - (100 / (1 + relative_strength))


def build_techno_fundamental_analysis(stock, insight, timeframe='swing'):
    hist_rows = stock.get('hist_json') or []
    closes = [
        _safe_float(row.get('Close'))
        for row in hist_rows
        if isinstance(row, dict) and _safe_float(row.get('Close')) is not None
    ]
    volumes = [
        _safe_float(row.get('Volume'))
        for row in hist_rows
        if isinstance(row, dict) and _safe_float(row.get('Volume')) is not None
    ]
    cmp = _safe_float(stock.get('current_price'))
    if cmp is None and closes:
        cmp = closes[-1]

    def dma(window):
        if len(closes) < window:
            return None
        return sum(closes[-window:]) / window

    dma20 = dma(20)
    dma50 = dma(50)
    dma200 = dma(200)
    rsi = _calculate_rsi(closes)

    recent_rows = hist_rows[-20:] if len(hist_rows) >= 20 else hist_rows
    recent_lows = [
        _safe_float(row.get('Low')) or _safe_float(row.get('Close'))
        for row in recent_rows
        if isinstance(row, dict)
    ]
    recent_highs = [
        _safe_float(row.get('High')) or _safe_float(row.get('Close'))
        for row in recent_rows
        if isinstance(row, dict)
    ]
    recent_lows = [value for value in recent_lows if value is not None]
    recent_highs = [value for value in recent_highs if value is not None]
    support = min(recent_lows) if recent_lows else None
    resistance = max(recent_highs) if recent_highs else None

    volume_trend = 'Volume data unavailable'
    if len(volumes) >= 20:
        recent_volume = sum(volumes[-5:]) / 5
        baseline_volume = sum(volumes[-20:]) / 20
        if baseline_volume > 0:
            ratio = recent_volume / baseline_volume
            volume_trend = (
                'Above 20-day average' if ratio >= 1.10
                else 'Below 20-day average' if ratio <= 0.90
                else 'Near 20-day average'
            )

    def distance(value):
        if cmp is None or value is None or value == 0:
            return None
        return ((cmp - value) / value) * 100

    essential = stock.get('company_essentials', {})
    pe_ratio = _safe_float(essential.get('pe_ratio'))
    market_cap = essential.get('market_cap', 'N/A')
    roe = essential.get('roe', 'N/A')
    roce = essential.get('roce', 'N/A')
    promoter = essential.get('promoter_holding', 'N/A')
    debt = essential.get('debt', 'N/A')

    target1 = None
    if cmp is not None and resistance is not None and resistance > cmp:
        target1 = resistance
    elif cmp is not None:
        target1 = cmp * 1.08

    target2 = (cmp * 1.15) if cmp is not None else None
    stop_candidates = [value for value in (support, dma20) if value is not None]
    stop_loss = min(stop_candidates) if stop_candidates and cmp is not None else support
    if stop_loss is not None and cmp is not None and stop_loss >= cmp:
        stop_loss = cmp * 0.97

    downside_pct = ((cmp - stop_loss) / cmp * 100) if cmp and stop_loss and cmp > stop_loss else None
    upside_pct = ((target1 - cmp) / cmp * 100) if cmp and target1 and target1 > cmp else None
    risk_reward = (upside_pct / downside_pct) if upside_pct and downside_pct and downside_pct > 0 else None

    if rsi is not None:
        if rsi > 70:
            rsi_note = 'Overbought — chasing risk'
        elif rsi < 40:
            rsi_note = 'Oversold / potential bounce zone'
        else:
            rsi_note = 'Neutral / healthy momentum'
    else:
        rsi_note = 'Unavailable'

    ma_status = 'Moving-average alignment unavailable'
    if cmp is not None:
        above_count = sum(value is not None and cmp >= value for value in (dma20, dma50, dma200))
        if dma20 is not None and dma50 is not None and dma200 is not None:
            if cmp > dma20 > dma50 > dma200:
                ma_status = 'Bullish alignment: CMP above 20/50/200-DMA'
            elif cmp < dma20 and cmp < dma50 and cmp < dma200:
                ma_status = 'Bearish alignment: CMP below 20/50/200-DMA'
            else:
                ma_status = f'Mixed alignment: CMP above {above_count} of 20/50/200-DMA'
        elif above_count:
            ma_status = f'Mixed alignment: CMP above {above_count} available moving averages'

    direction = insight.get('direction') if insight else None
    chart_pattern = insight.get('chart_pattern') if insight else None
    if cmp is not None and dma20 is not None:
        if abs(distance(dma20) or 0) <= 3:
            timing = 'Healthy mean-reversion / 20-DMA watch zone'
        elif cmp > dma20:
            timing = 'Trading above 20-DMA'
        else:
            timing = 'Trading below 20-DMA'
    else:
        timing = 'Chart timing unavailable'

    if cmp is None:
        decision = 'DATA UNAVAILABLE'
    elif ma_status.startswith('Bullish') and rsi is not None and rsi <= 70:
        decision = 'GO'
    elif ma_status.startswith('Bearish') or (rsi is not None and rsi > 75):
        decision = 'AVOID'
    else:
        decision = 'WAIT FOR DIP'

    return {
        'timeframe': timeframe,
        'cmp': cmp,
        'market_cap': market_cap,
        'sales_growth': essential.get('sales_growth', 'N/A'),
        'profit_growth': essential.get('profit_growth', 'N/A'),
        'pe_ratio': pe_ratio,
        'pb_ratio': _safe_float(essential.get('pb_ratio')),
        'roe': roe,
        'roce': roce,
        'promoter_holding': promoter,
        'debt': debt,
        'dma20': dma20,
        'dma20_distance': distance(dma20),
        'dma50': dma50,
        'dma50_distance': distance(dma50),
        'dma200': dma200,
        'dma200_distance': distance(dma200),
        'rsi': rsi,
        'rsi_note': rsi_note,
        'support': support,
        'resistance': resistance,
        'volume_trend': volume_trend,
        'chart_pattern': chart_pattern or 'No clear pattern detected',
        'ma_status': ma_status,
        'timing': timing,
        'target1': target1,
        'target2': target2,
        'stop_loss': stop_loss,
        'downside_pct': downside_pct,
        'upside_pct': upside_pct,
        'risk_reward': risk_reward,
        'direction': direction or 'Neutral',
        'decision': decision
    }


def _normalize_symbol(symbol):
    return (symbol or '').strip().split(',')[0].strip().upper()


def _canonical_company_name(symbol, provider_name=None):
    symbol_upper = _normalize_symbol(symbol)
    if symbol_upper == 'NSE':
        return STOCK_BASE_METADATA[symbol_upper]['name']
    return provider_name or symbol_upper


def _normalize_period(period):
    return (period or '1y').strip().lower()


def normalize_exchange(exchange):
    normalized = (exchange or 'NSE').strip().upper()
    return normalized if normalized in {'NSE', 'BSE'} else 'NSE'


def get_exchange_candidates(exchange):
    normalized = normalize_exchange(exchange)
    return [normalized, 'BSE' if normalized == 'NSE' else 'NSE']


def get_exchange_suffix(exchange):
    return '.NS' if normalize_exchange(exchange) == 'NSE' else '.BO'


def _load_nse_symbol_catalog():
    try:
        from nsetools import Nse
        nse = Nse()
        codes = nse.get_stock_codes()
        if isinstance(codes, dict):
            return [str(symbol).upper() for symbol in codes.keys() if str(symbol).strip()]
        if isinstance(codes, (list, tuple, set)):
            return [str(symbol).upper() for symbol in codes if str(symbol).strip()]
    except Exception:
        return []
    return []


def get_exchange_symbols(exchange='NSE'):
    normalized_exchange = normalize_exchange(exchange)
    with _exchange_symbol_cache_lock:
        cached_symbols = _exchange_symbol_cache.get(normalized_exchange)
        if cached_symbols is not None:
            return list(cached_symbols)

    if normalized_exchange == 'NSE':
        symbols = _load_nse_symbol_catalog()
        if symbols:
            symbols = sorted(set(symbols))
            with _exchange_symbol_cache_lock:
                _exchange_symbol_cache[normalized_exchange] = symbols
            return list(symbols)

    fallback_symbols = DEFAULT_STOCK_SYMBOLS if normalized_exchange == 'NSE' else DEFAULT_BSE_SYMBOLS
    with _exchange_symbol_cache_lock:
        _exchange_symbol_cache[normalized_exchange] = fallback_symbols
    return list(fallback_symbols)


def _stock_cache_key(symbol, period, preferred_exchange='NSE'):
    return (_normalize_symbol(symbol), _normalize_period(period), normalize_exchange(preferred_exchange))


def _build_stock_payload(stock):
    stock = copy.deepcopy(stock)
    profile = stock.setdefault('stock_profile', {})
    profile['company_name'] = _canonical_company_name(
        stock['symbol'],
        profile.get('company_name')
    )
    payload = {
        'symbol': stock['symbol'],
        'hist_json': stock.get('hist_json') or [],
        'current_price': stock.get('current_price'),
        'previous_close': stock.get('previous_close'),
        'price_change': stock.get('price_change'),
        'price_change_percent': stock.get('price_change_percent'),
        'market_time': stock.get('market_time') or '',
        'value_updated_at': stock.get('value_updated_at') or stock.get('market_time') or '--',
        'price_summary': stock.get('price_summary') or {},
        'company_essentials': stock.get('company_essentials') or {},
        'stock_profile': profile,
        'data_status': stock.get('data_status', 'partial'),
        'data_status_message': stock.get('data_status_message', ''),
        'data_sources': stock.get('data_sources') or [],
        'quote_status': stock.get('quote_status', 'unavailable'),
        'quote_source': stock.get('quote_source'),
        'data_updated_at': stock.get('data_updated_at'),
        'data_checked_at': stock.get('data_checked_at'),
        'stale_fields': stock.get('stale_fields') or [],
        'server_time': _current_ist_time_str(),
    }
    if stock.get('exchange_source'):
        payload['exchange_source'] = stock['exchange_source']
    if stock.get('error'):
        payload['error'] = stock['error']
    return payload


def _build_empty_stock_payload(symbol):
    """Safe payload shape returned when upstream market APIs are temporarily unavailable."""
    symbol_upper = _normalize_symbol(symbol)
    base_meta = STOCK_BASE_METADATA.get(symbol_upper, {})
    return {
        'symbol': symbol_upper,
        'hist_json': [],
        'current_price': None,
        'previous_close': None,
        'price_change': None,
        'price_change_percent': None,
        'market_time': '',
        'value_updated_at': '--',
        'price_summary': {
            'today_high': None,
            'today_low': None,
            'week_high': None,
            'week_low': None
        },
        'company_essentials': {
            'market_cap': 'N/A',
            'enterprise_value': 'N/A',
            'no_of_shares': 'N/A',
            'pe_ratio': 'N/A',
            'pb_ratio': 'N/A',
            'face_value': 'N/A',
            'div_yield': 'N/A',
            'book_value': 'N/A',
            'cash': 'N/A',
            'debt': 'N/A',
            'eps': 'N/A',
            'roe': 'N/A',
            'roce': 'N/A',
            'promoter_holding': 'N/A',
            'sales_growth': 'N/A',
            'profit_growth': 'N/A'
        },
        'stock_profile': {
            'company_name': base_meta.get('name', symbol_upper),
            'sector': base_meta.get('sector', 'N/A'),
            'industry': 'N/A',
            'summary': '',
            'website': '',
            'exchange': 'NSE',
            'market_state': ''
        },
        'data_status': 'unavailable',
        'data_status_message': 'No price, historical, or company data is currently available from the configured providers.',
        'data_sources': [],
        'quote_status': 'unavailable',
        'data_updated_at': None,
        'data_checked_at': _current_ist_time_str(),
        'stale_fields': [],
        'server_time': _current_ist_time_str(),
        'error': None
    }


def _is_missing_stock_value(value):
    return value is None or (
        isinstance(value, str) and value.strip().casefold() in {'', 'n/a', '--'}
    )


def _has_market_data(payload):
    if not payload:
        return False
    if _safe_float(payload.get('current_price')) is not None:
        return True
    return any(
        _safe_float(row.get('Close')) is not None
        for row in payload.get('hist_json', [])
        if isinstance(row, dict)
    )


def _has_cached_stock_data(payload):
    if _has_market_data(payload):
        return True
    profile = payload.get('stock_profile', {})
    if any(
        not _is_missing_stock_value(profile.get(field))
        for field in ('industry', 'summary', 'website')
    ):
        return True
    essentials = payload.get('company_essentials', {})
    return any(
        not _is_missing_stock_value(value)
        for value in essentials.values()
    )


def _merge_missing_stock_values(payload, previous_payload):
    merged = copy.deepcopy(payload)
    stale_fields = []

    for field in (
        'current_price', 'previous_close', 'price_change',
        'price_change_percent', 'market_time', 'value_updated_at'
    ):
        if _is_missing_stock_value(merged.get(field)) and not _is_missing_stock_value(previous_payload.get(field)):
            merged[field] = copy.deepcopy(previous_payload[field])
            stale_fields.append(field)

    if not merged.get('hist_json') and previous_payload.get('hist_json'):
        merged['hist_json'] = copy.deepcopy(previous_payload['hist_json'])
        stale_fields.append('hist_json')

    for group in ('price_summary', 'company_essentials', 'stock_profile'):
        values = merged.setdefault(group, {})
        previous_values = previous_payload.get(group, {})
        for field, value in previous_values.items():
            current_value = values.get(field)
            is_symbol_placeholder = (
                group == 'stock_profile'
                and field == 'company_name'
                and current_value == merged.get('symbol')
            )
            if (
                (_is_missing_stock_value(current_value) or is_symbol_placeholder)
                and not _is_missing_stock_value(value)
            ):
                values[field] = copy.deepcopy(value)
                stale_fields.append(f'{group}.{field}')

    merged['stale_fields'] = sorted(set(merged.get('stale_fields', []) + stale_fields))
    if stale_fields and merged.get('data_status') == 'available':
        merged['data_status'] = 'partial'
        merged['data_status_message'] = (
            'Some provider fields were unavailable; cached values are shown for missing fields.'
        )
    return merged


def _stock_cache_ttl(payload):
    if payload.get('data_status') == 'available':
        return STOCK_CACHE_TTL_SECONDS
    return STOCK_FAILURE_CACHE_TTL_SECONDS


def _refresh_stock_cache_once(symbol, period, preferred_exchange='NSE'):
    normalized_symbol = _normalize_symbol(symbol)
    normalized_period = _normalize_period(period)
    normalized_exchange = normalize_exchange(preferred_exchange)

    if not normalized_symbol:
        raise ValueError('Invalid symbol')

    key = (normalized_symbol, normalized_period, normalized_exchange)
    with _stock_cache_lock:
        previous_payload = copy.deepcopy(_stock_cache.get(key, {}))

    stock = get_stock_data(normalized_symbol, period=normalized_period, preferred_exchange=normalized_exchange)
    payload = _build_stock_payload(stock)
    checked_at = _current_ist_time_str()
    payload['data_checked_at'] = checked_at

    if (
        previous_payload
        and _has_market_data(previous_payload)
        and not _has_market_data(payload)
    ):
        payload = copy.deepcopy(previous_payload)
        payload['data_status'] = 'stale'
        payload['data_status_message'] = (
            'The latest provider refresh returned no usable price data; showing the last cached values.'
        )
        payload['stale_fields'] = ['cached_snapshot']
        payload['data_checked_at'] = checked_at
        payload['server_time'] = checked_at
    elif previous_payload and not _has_cached_stock_data(payload) and _has_cached_stock_data(previous_payload):
        payload = copy.deepcopy(previous_payload)
        payload['data_status'] = 'stale'
        payload['data_status_message'] = (
            'The latest provider refresh returned no usable data; showing the last cached values.'
        )
        payload['stale_fields'] = ['cached_snapshot']
        payload['data_checked_at'] = checked_at
        payload['server_time'] = checked_at
    elif previous_payload:
        payload = _merge_missing_stock_values(payload, previous_payload)

    with _stock_cache_lock:
        _stock_cache[key] = copy.deepcopy(payload)
        _stock_cache_fetched_at[key] = time_module.monotonic()

    return copy.deepcopy(payload)


def get_stock_payload_snapshot(symbol, period='1y', preferred_exchange='NSE'):
    key = _stock_cache_key(symbol, period, preferred_exchange)
    normalized_symbol, normalized_period, normalized_exchange = key

    if not normalized_symbol:
        raise ValueError('Invalid symbol')

    with _stock_cache_lock:
        refresh_lock = _stock_cache_refresh_locks.setdefault(key, threading.Lock())

    with refresh_lock:
        with _stock_cache_lock:
            payload = _stock_cache.get(key)
            fetched_at = _stock_cache_fetched_at.get(key)
            if (
                payload
                and fetched_at is not None
                and time_module.monotonic() - fetched_at < _stock_cache_ttl(payload)
            ):
                return copy.deepcopy(payload)

        try:
            return _refresh_stock_cache_once(
                normalized_symbol,
                normalized_period,
                normalized_exchange
            )
        except Exception as exc:
            app.logger.warning(
                'Market data refresh failed for %s (%s): %s',
                normalized_symbol,
                type(exc).__name__,
                str(exc).replace('\n', ' ')[:200]
            )
            checked_at = _current_ist_time_str()
            with _stock_cache_lock:
                previous_payload = copy.deepcopy(_stock_cache.get(key, {}))

            if _has_cached_stock_data(previous_payload):
                payload = previous_payload
                payload['data_status'] = 'stale'
                payload['data_status_message'] = (
                    'The latest provider refresh failed; showing the last cached values.'
                )
                payload['stale_fields'] = ['cached_snapshot']
            else:
                payload = _build_empty_stock_payload(normalized_symbol)
                payload['data_status_message'] = (
                    'Market data providers could not return usable data for this request.'
                )
            payload['data_checked_at'] = checked_at
            payload['server_time'] = checked_at

            with _stock_cache_lock:
                _stock_cache[key] = copy.deepcopy(payload)
                _stock_cache_fetched_at[key] = time_module.monotonic()
            return copy.deepcopy(payload)


def get_stock_data(symbol, period='7d', table_period='7d', preferred_exchange='NSE'):
    import yfinance as yf
    from yahooquery import Ticker
    import pandas as pd

    symbol = _normalize_symbol(symbol)
    preferred_exchange = normalize_exchange(preferred_exchange)
    exchange_candidates = get_exchange_candidates(preferred_exchange)
    yahoo_provider_failed = False

    def _should_pause_yahoo_requests(exc):
        response = getattr(exc, 'response', None)
        status_code = getattr(exc, 'status_code', None) or getattr(response, 'status_code', None)
        message = f'{type(exc).__name__} {exc}'.casefold()
        return (
            status_code in {401, 403, 429}
            or any(
                marker in message
                for marker in (
                    'unauthorized', 'invalid crumb', 'too many requests',
                    'rate limit', 'ratelimit', 'timeout', 'timed out'
                )
            )
        )

    def _record_yahoo_failure(provider, ticker_symbol, exc):
        nonlocal yahoo_provider_failed
        yahoo_provider_failed = yahoo_provider_failed or _should_pause_yahoo_requests(exc)
        app.logger.warning(
            '%s lookup failed for %s (%s): %s',
            provider,
            ticker_symbol,
            type(exc).__name__,
            str(exc).replace('\n', ' ')[:200]
        )

    nse_data = {}
    nse_started_at = time_module.monotonic()
    try:
        quote_data = get_nse().get_quote(symbol.lower())
        if isinstance(quote_data, dict):
            nse_data = quote_data
            if not any(nse_data.values()):
                app.logger.warning(
                    'market_data provider=nse operation=quote symbol=%s outcome=empty '
                    'elapsed_ms=%d',
                    symbol,
                    round((time_module.monotonic() - nse_started_at) * 1000)
                )
            else:
                app.logger.info(
                    'market_data provider=nse operation=quote symbol=%s outcome=success '
                    'fields=%d elapsed_ms=%d',
                    symbol,
                    len(nse_data),
                    round((time_module.monotonic() - nse_started_at) * 1000)
                )
        else:
            app.logger.warning(
                'market_data provider=nse operation=quote symbol=%s outcome=invalid '
                'response_type=%s elapsed_ms=%d',
                symbol,
                type(quote_data).__name__,
                round((time_module.monotonic() - nse_started_at) * 1000)
            )
    except Exception as exc:
        app.logger.warning(
            'market_data provider=nse operation=quote symbol=%s outcome=error '
            'error_type=%s elapsed_ms=%d message=%s',
            symbol,
            type(exc).__name__,
            round((time_module.monotonic() - nse_started_at) * 1000),
            str(exc).replace('\n', ' ')[:200]
        )

    def _build_exchange_payload(exchange_name):
        period_map = {
            '1w': '5d',
            '1m': '1mo',
            '3m': '3mo',
            '6m': '6mo',
            '1y': '1y',
            '3y': '3y',
            '5y': '5y'
        }
        yf_period = period_map.get(period, period)
        suffix = get_exchange_suffix(exchange_name)
        yf_symbol = symbol.upper() + suffix
        ticker = yf.Ticker(yf_symbol)

        history_started_at = time_module.monotonic()
        history_error = None
        try:
            if period == '1d':
                hist = _run_yf_call(
                    ticker.history,
                    period='1d',
                    interval='5m',
                    timeout=10,
                    raise_errors=True
                ).reset_index()
                if 'Datetime' in hist.columns:
                    date_series = pd.to_datetime(hist['Datetime'])
                else:
                    date_series = pd.to_datetime(hist['Date'])

                if date_series.dt.tz is None:
                    date_series = date_series.dt.tz_localize('UTC')
                date_series = date_series.dt.tz_convert('Asia/Kolkata')
                hist['Date'] = date_series.dt.strftime('%Y-%m-%d %H:%M:%S')
            else:
                hist = _run_yf_call(
                    ticker.history,
                    period=yf_period,
                    timeout=10,
                    raise_errors=True
                ).reset_index()
                hist['Date'] = pd.to_datetime(hist['Date']).dt.strftime('%Y-%m-%d')
        except Exception as exc:
            history_error = exc
            _record_yahoo_failure('yfinance history', yf_symbol, exc)
            hist = pd.DataFrame(columns=['Date', 'Close', 'Volume'])

        history_outcome = (
            'error' if history_error else 'empty' if hist.empty else 'success'
        )
        app.logger.info(
            'market_data provider=yfinance operation=history ticker=%s outcome=%s '
            'rows=%d elapsed_ms=%d',
            yf_symbol,
            history_outcome,
            len(hist.index),
            round((time_module.monotonic() - history_started_at) * 1000)
        )
        if hist.empty:
            app.logger.warning('yfinance history returned no rows for %s', yf_symbol)
        if 'Close' not in hist.columns:
            hist['Close'] = None
        if 'Volume' not in hist.columns:
            hist['Volume'] = 0

        hist_data = hist[['Date', 'Close', 'Volume']].to_dict(orient='records')

        info_started_at = time_module.monotonic()
        info_error = None
        try:
            if yahoo_provider_failed:
                info = {}
            else:
                raw_info = _run_yf_call(lambda: ticker.info)
                info = raw_info if isinstance(raw_info, dict) else {}
        except Exception as exc:
            info_error = exc
            info = {}
            _record_yahoo_failure('yfinance info', yf_symbol, exc)
        else:
            if not info:
                app.logger.warning('yfinance info returned no fields for %s', yf_symbol)
        info_outcome = (
            'skipped' if yahoo_provider_failed and info_error is None
            else 'error' if info_error else 'empty' if not info else 'success'
        )
        app.logger.info(
            'market_data provider=yfinance operation=info ticker=%s outcome=%s '
            'fields=%d elapsed_ms=%d',
            yf_symbol,
            info_outcome,
            len(info),
            round((time_module.monotonic() - info_started_at) * 1000)
        )

        def _safe_yq_section(section):
            if isinstance(section, dict):
                return section
            return {}

        yq_modules = {}
        yq_errors = []
        raw_modules = {}
        yahooquery_started_at = time_module.monotonic()
        if yahoo_provider_failed:
            yq_errors.append('skipped after an authorization, rate-limit, or timeout error')
        else:
            try:
                yq_ticker = Ticker(yf_symbol)
                raw_modules = _safe_yq_section(yq_ticker.get_modules([
                    'summaryProfile',
                    'summaryDetail',
                    'financialData',
                    'price',
                    'quoteType'
                ]))
                yq_modules = _safe_yq_section(raw_modules.get(yf_symbol, {}))
                if raw_modules.get('error'):
                    yq_errors.append(str(raw_modules['error'])[:160])
            except Exception as exc:
                yq_errors.append(
                    f'{type(exc).__name__}: {str(exc).replace(chr(10), " ")[:160]}'
                )
                _record_yahoo_failure('yahooquery metadata', yf_symbol, exc)

        yq_profile = _safe_yq_section(yq_modules.get('summaryProfile'))
        yq_detail = _safe_yq_section(yq_modules.get('summaryDetail'))
        yq_financial = _safe_yq_section(yq_modules.get('financialData'))
        yq_price = _safe_yq_section(yq_modules.get('price'))
        yq_quote = _safe_yq_section(yq_modules.get('quoteType'))
        yq_empty_sections = [
            name for name, section in (
                ('summaryProfile', yq_profile),
                ('summaryDetail', yq_detail),
                ('financialData', yq_financial),
                ('price', yq_price),
                ('quoteType', yq_quote)
            )
            if not section
        ]
        if yq_empty_sections or yq_errors:
            app.logger.warning(
                'Yahooquery metadata for %s: empty_sections=%s errors=%s',
                yf_symbol,
                ','.join(yq_empty_sections) or 'none',
                '; '.join(yq_errors) or 'none'
            )
        yahooquery_outcome = (
            'skipped' if yahoo_provider_failed
            else 'empty' if len(yq_empty_sections) == 5
            else 'partial' if yq_empty_sections or yq_errors
            else 'success'
        )
        app.logger.info(
            'market_data provider=yahooquery operation=metadata ticker=%s outcome=%s '
            'sections=%d empty_sections=%d elapsed_ms=%d',
            yf_symbol,
            yahooquery_outcome,
            5 - len(yq_empty_sections),
            len(yq_empty_sections),
            round((time_module.monotonic() - yahooquery_started_at) * 1000)
        )
        if raw_modules.get('error'):
            _record_yahoo_failure(
                'yahooquery metadata',
                yf_symbol,
                RuntimeError(str(raw_modules['error']))
            )

        yfinance_fields = {
            'Current Price': info.get('currentPrice'),
            'Previous Close': info.get('previousClose'),
            '52 Week High': info.get('fiftyTwoWeekHigh'),
            '52 Week Low': info.get('fiftyTwoWeekLow'),
            'Market Cap': info.get('marketCap'),
            'P/E Ratio': info.get('trailingPE'),
            'Sector': info.get('sector'),
            'Website': info.get('website')
        }

        price_summary = {
            'today_high': yq_detail.get('dayHigh') or info.get('dayHigh'),
            'today_low': yq_detail.get('dayLow') or info.get('dayLow'),
            'week_high': info.get('fiftyTwoWeekHigh'),
            'week_low': info.get('fiftyTwoWeekLow')
        }

        current_price = _safe_float(yq_price.get('regularMarketPrice'))
        current_price_source = 'Yahooquery quote' if current_price is not None else None
        if current_price is None:
            current_price = _safe_float(info.get('currentPrice'))
            if current_price is not None:
                current_price_source = 'Yahoo Finance quote'

        previous_close = _safe_float(yq_price.get('regularMarketPreviousClose'))
        if previous_close is None:
            previous_close = _safe_float(info.get('previousClose'))

        history_closes = [
            close for close in (_safe_float(row.get('Close')) for row in hist_data)
            if close is not None
        ]
        nse_current_price = _safe_float(nse_data.get('lastPrice') or nse_data.get('ltp'))
        nse_previous_close = _safe_float(nse_data.get('previousClose') or nse_data.get('prevClose'))
        if current_price is None and nse_current_price is not None:
            current_price = nse_current_price
            current_price_source = 'NSE quote'
        if previous_close is None and nse_previous_close is not None:
            previous_close = nse_previous_close

        quote_status = 'provider' if current_price_source else 'unavailable'
        if current_price is None and history_closes:
            current_price = history_closes[-1]
            current_price_source = 'Yahoo Finance historical close'
            quote_status = 'historical'
        if previous_close is None and period != '1d' and len(history_closes) > 1:
            previous_close = history_closes[-2]

        change = None
        change_percent = None
        if current_price is not None and previous_close is not None:
            change = current_price - previous_close
            if previous_close != 0:
                change_percent = change / previous_close

        nse_info = {
            'Last Traded Price': nse_data.get('lastPrice'),
            'Day High': nse_data.get('dayHigh'),
            'Day Low': nse_data.get('dayLow'),
            '52 Week High': nse_data.get('high52'),
            '52 Week Low': nse_data.get('low52'),
            'Volume': nse_data.get('quantityTraded')
        } if nse_data else {}
        promoter_holding_value = nse_data.get('promoterHolding')

        company_essentials = {
            'market_cap': format_inr_crore(yq_price.get('marketCap') or info.get('marketCap')),
            'enterprise_value': format_inr_crore(yq_financial.get('enterpriseValue')),
            'no_of_shares': format_inr(yq_financial.get('sharesOutstanding') or info.get('sharesOutstanding')),
            'pe_ratio': safe_value(yq_financial.get('trailingPE') or yq_detail.get('trailingPE') or info.get('trailingPE')),
            'pb_ratio': safe_value(yq_financial.get('priceToBook') or info.get('priceToBook')),
            'face_value': safe_value(info.get('faceValue')),
            'div_yield': format_percent(yq_detail.get('dividendYield')),
            'book_value': format_inr(yq_financial.get('bookValue')),
            'cash': format_inr_crore(yq_financial.get('totalCash')),
            'debt': format_inr_crore(yq_financial.get('totalDebt')),
            'eps': safe_value(yq_financial.get('trailingEps') or info.get('trailingEps')),
            'roe': format_percent(yq_financial.get('returnOnEquity')),
            'roce': format_percent(yq_financial.get('returnOnAssets')),
            'promoter_holding': safe_value(promoter_holding_value),
            'sales_growth': 'N/A',
            'profit_growth': 'N/A'
        }

        company_info = {
            'company_name': _canonical_company_name(
                symbol,
                yq_quote.get('longName') or yq_quote.get('shortName') or info.get('shortName')
            ),
            'sector': yq_profile.get('sectorDisp') or info.get('sector'),
            'industry': yq_profile.get('industryDisp') or info.get('industry'),
            'summary': yq_profile.get('longBusinessSummary') or '',
            'website': yq_profile.get('website') or info.get('website'),
            'exchange': exchange_name,
            'market_state': yq_price.get('marketState') or ''
        }

        nse_market_time = (
            nse_data.get('lastUpdateTime')
            or nse_data.get('lastUpdate')
            or nse_data.get('tradeTime')
            or ''
        )

        market_time = yq_price.get('regularMarketTime') or info.get('regularMarketTime') or ''
        if isinstance(market_time, (int, float)) and market_time > 0:
            from datetime import datetime, timezone, timedelta
            india_tz = timezone(timedelta(hours=5, minutes=30))
            try:
                market_time = datetime.fromtimestamp(market_time, tz=timezone.utc).astimezone(india_tz).strftime('%Y-%m-%d %H:%M %Z')
            except Exception:
                market_time = str(market_time)

        if not market_time:
            market_time = nse_market_time or ''

        has_history = bool(history_closes)
        yq_has_metadata = bool(
            yq_profile or yq_financial or yq_quote
            or any(
                yq_detail.get(field)
                for field in ('trailingPE', 'forwardPE', 'priceToBook', 'dividendYield')
            )
        )
        yf_has_metadata = bool(any(
                info.get(field)
                for field in (
                    'shortName', 'sector', 'industry', 'website',
                    'trailingPE', 'priceToBook', 'bookValue', 'returnOnEquity'
                )
        ))
        has_metadata = yq_has_metadata or yf_has_metadata
        data_sources = []
        if has_history:
            data_sources.append('Yahoo Finance historical prices')
        if current_price_source and current_price_source != 'Yahoo Finance historical close':
            data_sources.append(current_price_source)
        if yq_has_metadata:
            data_sources.append('Yahooquery metadata')
        if yf_has_metadata:
            data_sources.append('Yahoo Finance metadata')

        if current_price_source and current_price_source != 'Yahoo Finance historical close' and has_history and has_metadata:
            data_status = 'available'
            data_status_message = 'Provider quote, historical prices, and company metadata are available.'
        elif current_price is not None or has_history or has_metadata:
            data_status = 'partial'
            missing_parts = []
            if quote_status == 'historical':
                missing_parts.append('No provider quote was returned; the latest historical close is shown.')
            elif quote_status == 'unavailable':
                missing_parts.append('Current quote is unavailable.')
            if not has_history:
                missing_parts.append('Historical prices are unavailable.')
            if not has_metadata:
                missing_parts.append('Company and fundamental metadata are unavailable.')
            data_status_message = ' '.join(missing_parts) or 'Some market-data fields are unavailable.'
        else:
            data_status = 'unavailable'
            data_status_message = (
                'No price, historical, or company data was returned by Yahoo Finance or NSE.'
            )

        if nse_data and (nse_current_price is not None or nse_previous_close is not None):
            if 'NSE quote' not in data_sources:
                data_sources.append('NSE quote')
        latest_history_time = hist_data[-1].get('Date') if hist_data else None
        data_updated_at = market_time or latest_history_time

        return {
            'symbol': symbol.upper(),
            'yfinance_fields': yfinance_fields,
            'nse_fields': nse_info,
            'hist_json': hist_data,
            'stock_profile': company_info,
            'price_summary': price_summary,
            'company_essentials': company_essentials,
            'current_price': current_price,
            'previous_close': previous_close,
            'price_change': change,
            'price_change_percent': change_percent,
            'market_time': market_time,
            'exchange_source': exchange_name,
            'data_status': data_status,
            'data_status_message': data_status_message,
            'data_sources': data_sources,
            'quote_status': quote_status,
            'quote_source': current_price_source,
            'data_updated_at': data_updated_at,
            'value_updated_at': data_updated_at or '--',
            'error': None
        }

    result_payload = None
    actual_exchange_source = None

    for exchange_name in exchange_candidates:
        try:
            candidate_payload = _build_exchange_payload(exchange_name)
        except Exception as exc:
            app.logger.warning(
                'Market data lookup failed for %s on %s (%s): %s',
                symbol,
                exchange_name,
                type(exc).__name__,
                str(exc).replace('\n', ' ')[:200]
            )
            continue

        if (
            result_payload is None
            or (
                not _has_cached_stock_data(result_payload)
                and _has_cached_stock_data(candidate_payload)
            )
        ):
            result_payload = candidate_payload
            actual_exchange_source = exchange_name
        if candidate_payload.get('current_price') is not None:
            result_payload = candidate_payload
            actual_exchange_source = exchange_name
            break
        if yahoo_provider_failed:
            break

    if result_payload is None:
        return _build_empty_stock_payload(symbol)

    result_payload['stock_profile']['exchange'] = actual_exchange_source or preferred_exchange
    result_payload['exchange_source'] = actual_exchange_source or preferred_exchange
    app.logger.info(
        'market_data summary symbol=%s preferred_exchange=%s selected_exchange=%s '
        'data_status=%s quote_status=%s quote_source=%s history_rows=%d sources=%s',
        symbol,
        preferred_exchange,
        actual_exchange_source or preferred_exchange,
        result_payload.get('data_status', 'unavailable'),
        result_payload.get('quote_status', 'unavailable'),
        (result_payload.get('quote_source') or 'none').replace(' ', '_'),
        len(result_payload.get('hist_json') or []),
        '|'.join(
            source.replace(' ', '_')
            for source in (result_payload.get('data_sources') or [])
        ) or 'none'
    )
    return {
        'symbol': symbol.upper(),
        'yfinance_fields': result_payload.get('yfinance_fields', {}),
        'nse_fields': result_payload.get('nse_fields', {}),
        'hist_json': result_payload.get('hist_json', []),
        'stock_profile': result_payload.get('stock_profile', {}),
        'price_summary': result_payload.get('price_summary', {}),
        'company_essentials': result_payload.get('company_essentials', {}),
        'current_price': result_payload.get('current_price'),
        'previous_close': result_payload.get('previous_close'),
        'price_change': result_payload.get('price_change'),
        'price_change_percent': result_payload.get('price_change_percent'),
        'market_time': result_payload.get('market_time', ''),
        'data_status': result_payload.get('data_status', 'unavailable'),
        'data_status_message': result_payload.get('data_status_message', ''),
        'data_sources': result_payload.get('data_sources', []),
        'quote_status': result_payload.get('quote_status', 'unavailable'),
        'quote_source': result_payload.get('quote_source'),
        'data_updated_at': result_payload.get('data_updated_at'),
        'value_updated_at': result_payload.get('value_updated_at') or '--',
        'error': result_payload.get('error')
    }

def get_trending_stocks():
    """Fetch trending stocks data for the home page based on recent searches."""
    trending_symbols = get_top_searched_symbols(limit=5)
    fallback_data = _build_dynamic_fallback_data(trending_symbols)

    trending = []
    for symbol in trending_symbols:
        symbol_upper = _normalize_symbol(symbol)
        stock_info = fallback_data.get(symbol_upper, {
            'name': STOCK_BASE_METADATA.get(symbol_upper, {}).get('name', symbol_upper),
            'sector': STOCK_BASE_METADATA.get(symbol_upper, {}).get('sector', 'N/A'),
            'price': 'N/A',
            'change': '0.00',
            'updated_at': '--',
            'data_status': 'unavailable',
            'data_status_message': 'No market price is currently available.'
        })

        try:
            live_stock = get_stock_payload_snapshot(symbol_upper, period='7d')
            current_price = live_stock.get('current_price')
            change_pct = live_stock.get('price_change_percent')
            if _safe_float(current_price) is not None:
                stock_info = {
                    'name': STOCK_BASE_METADATA['NSE']['name'] if symbol_upper == 'NSE' else live_stock['stock_profile'].get('company_name', symbol_upper),
                    'sector': STOCK_BASE_METADATA['NSE']['sector'] if symbol_upper == 'NSE' else live_stock['stock_profile'].get('sector', 'N/A'),
                    'price': f"{current_price:.2f}",
                    'change': f"{change_pct * 100:.2f}" if isinstance(change_pct, (int, float)) else '0.00',
                    'updated_at': live_stock.get('value_updated_at', '--'),
                    'data_status': live_stock.get('data_status', 'partial'),
                    'data_status_message': live_stock.get('data_status_message', '')
                }
                if live_stock.get('quote_status') == 'provider':
                    _update_fallback_snapshot(symbol_upper, stock_info)
            elif stock_info.get('price') != 'N/A':
                stock_info['data_status'] = 'stale'
                stock_info['data_status_message'] = (
                    'Showing the last saved market snapshot; the latest provider refresh was unavailable.'
                )
            else:
                stock_info['data_status'] = 'unavailable'
                stock_info['data_status_message'] = live_stock.get(
                    'data_status_message',
                    'No market price is currently available.'
                )
        except Exception as exc:
            app.logger.warning(
                'Trending stock lookup failed for %s (%s): %s',
                symbol_upper,
                type(exc).__name__,
                str(exc).replace('\n', ' ')[:200]
            )

        trending.append({
            'symbol': symbol_upper,
            'name': stock_info['name'],
            'sector': stock_info['sector'],
            'price': stock_info['price'],
            'change': stock_info['change'],
            'updated_at': stock_info.get('updated_at', '--'),
            'data_status': stock_info.get('data_status', 'unknown'),
            'data_status_message': stock_info.get('data_status_message', '')
        })

    return trending



def _format_ist_time_from_epoch(epoch_seconds):
    """Convert epoch seconds to HH:MM:SS IST format."""
    try:
        ist_tz = timezone(timedelta(hours=5, minutes=30))
        ts = float(epoch_seconds)
        return datetime.fromtimestamp(ts, tz=timezone.utc).astimezone(ist_tz).strftime('%H:%M:%S IST')
    except Exception:
        return None


def _current_ist_time_str():
    ist_tz = timezone(timedelta(hours=5, minutes=30))
    return datetime.now(timezone.utc).astimezone(ist_tz).strftime('%H:%M:%S IST')


def _refresh_index_cache_once():
    global _index_cache_updated_monotonic
    with _index_refresh_lock:
        market_open = is_indian_market_open()
        with _index_cache_lock:
            previous_indices = _index_cache.get('indices', {})
            previous_payload = dict(_index_cache)
            updated_at = _index_cache_updated_monotonic

        refresh_interval = (
            INDEX_OPEN_REFRESH_SECONDS if market_open
            else INDEX_CLOSED_REFRESH_SECONDS
        )
        if (
            previous_indices
            and updated_at is not None
            and time_module.monotonic() - updated_at < refresh_interval
        ):
            return previous_payload

        fresh_indices = fetch_index_quote_data()
        indices = {}
        now_ist = _current_ist_time_str()
        for index_id, index_info in fresh_indices.items():
            previous = previous_indices.get(index_id, {})
            prev_signature = (
                previous.get('last'),
                previous.get('change'),
                previous.get('percent')
            )
            curr_signature = (
                index_info.get('last'),
                index_info.get('change'),
                index_info.get('percent')
            )

            api_time = index_info.get('api_time')
            prev_updated_at = previous.get('updated_at')

            if curr_signature != prev_signature:
                updated_at = api_time or now_ist
            else:
                updated_at = prev_updated_at or api_time or '--'

            merged = dict(index_info)
            merged['updated_at'] = updated_at
            merged.pop('api_time', None)
            indices[index_id] = merged

        payload = {
            'market_open': market_open,
            'indices': indices,
            'server_time': _current_ist_time_str()
        }
        with _index_cache_lock:
            _index_cache.update(payload)
            _index_cache_updated_monotonic = time_module.monotonic()
        return payload


def _index_updater_loop():
    """Background updater that keeps index cache fresh for low-latency API responses."""
    while True:
        try:
            payload = _refresh_index_cache_once()
            sleep_seconds = (
                INDEX_OPEN_REFRESH_SECONDS if payload.get('market_open')
                else INDEX_CLOSED_REFRESH_SECONDS
            )
        except Exception as exc:
            app.logger.warning(
                'market_data provider=index_cache operation=refresh outcome=error '
                'error_type=%s message=%s',
                type(exc).__name__,
                str(exc).replace('\n', ' ')[:200]
            )
            sleep_seconds = INDEX_CLOSED_REFRESH_SECONDS
        time_module.sleep(sleep_seconds)


def ensure_index_updater_started():
    global _index_updater_thread
    if _index_updater_thread and _index_updater_thread.is_alive():
        return

    with _index_cache_lock:
        if _index_updater_thread and _index_updater_thread.is_alive():
            return

        _index_updater_thread = threading.Thread(
            target=_index_updater_loop,
            name='index-cache-updater',
            daemon=True
        )
        _index_updater_thread.start()


def get_index_payload_snapshot():
    ensure_index_updater_started()

    with _index_cache_lock:
        has_data = bool(_index_cache.get('indices'))
        payload = dict(_index_cache)

    if has_data:
        return payload

    # First request fallback before thread completes initial cycle.
    return _refresh_index_cache_once()


def get_nse_exchange_calendar():
    """Lazily load NSE trading calendar used for holiday/session checks."""
    global _nse_exchange_calendar
    if _nse_exchange_calendar is None:
        try:
            import exchange_calendars as xcals
            _nse_exchange_calendar = xcals.get_calendar("XNSE")
        except Exception:
            # If calendar lib is unavailable, keep a disabled sentinel.
            _nse_exchange_calendar = False
    return _nse_exchange_calendar


def is_nse_trading_holiday(date_ist):
    """Return True if date is a non-session day on NSE (includes exchange holidays)."""
    calendar = get_nse_exchange_calendar()
    if not calendar:
        return False

    try:
        import pandas as pd
        session_label = pd.Timestamp(date_ist)
        return not calendar.is_session(session_label)
    except Exception:
        return False


def is_indian_market_open(now_utc=None):
    """Return True during regular NSE/BSE cash session hours (Mon-Fri, 09:15-15:30 IST), excluding exchange holidays."""
    if now_utc is None:
        now_utc = datetime.now(timezone.utc)

    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=timezone.utc)

    ist_tz = timezone(timedelta(hours=5, minutes=30))
    now_ist = now_utc.astimezone(ist_tz)

    if now_ist.weekday() >= 5:
        return False

    if is_nse_trading_holiday(now_ist.date()):
        return False

    market_open_time = time(9, 15)
    market_close_time = time(15, 30)
    return market_open_time <= now_ist.time() <= market_close_time


def _fetch_sensex_quote():
    """Fetch SENSEX with multiple fallbacks because yfinance.info can be stale/intermittent."""
    import yfinance as yf

    ticker = yf.Ticker('^BSESN')
    quote = {
        'last': None,
        'previousClose': None,
        'percentChange': None,
        'variation': None,
        'marketTime': None
    }
    yahoo_provider_failed = False

    try:
        fast_info = getattr(ticker, 'fast_info', {}) or {}
        quote['last'] = _safe_float(fast_info.get('lastPrice') or fast_info.get('last_price'))
        quote['previousClose'] = _safe_float(fast_info.get('previousClose') or fast_info.get('previous_close'))
    except Exception as exc:
        yahoo_provider_failed = True
        app.logger.warning(
            'market_data provider=yfinance operation=index_fast_info ticker=^BSESN '
            'outcome=error error_type=%s message=%s',
            type(exc).__name__,
            str(exc).replace('\n', ' ')[:160]
        )

    try:
        if not yahoo_provider_failed and quote['last'] is None:
            intraday = _run_yf_call(
                ticker.history,
                period='1d',
                interval='1m',
                timeout=10,
                raise_errors=True
            )
            if intraday is not None and not intraday.empty and 'Close' in intraday:
                last_close = intraday['Close'].dropna()
                if not last_close.empty:
                    quote['last'] = _safe_float(last_close.iloc[-1])

        if not yahoo_provider_failed and quote['previousClose'] is None:
            daily = _run_yf_call(
                ticker.history,
                period='5d',
                interval='1d',
                timeout=10,
                raise_errors=True
            )
            if daily is not None and not daily.empty and 'Close' in daily:
                daily_close = daily['Close'].dropna()
                if len(daily_close) >= 2:
                    quote['previousClose'] = _safe_float(daily_close.iloc[-2])
                elif len(daily_close) == 1:
                    quote['previousClose'] = _safe_float(daily_close.iloc[-1])
    except Exception as exc:
        yahoo_provider_failed = True
        app.logger.warning(
            'market_data provider=yfinance operation=index_history ticker=^BSESN '
            'outcome=error error_type=%s message=%s',
            type(exc).__name__,
            str(exc).replace('\n', ' ')[:160]
        )

    try:
        if yahoo_provider_failed:
            app.logger.info(
                'market_data provider=yfinance operation=index_info ticker=^BSESN '
                'outcome=skipped reason=previous_provider_error'
            )
        elif quote['last'] is None or quote['previousClose'] is None:
            info = _run_yf_call(lambda: ticker.info) or {}
            quote['last'] = quote['last'] or _safe_float(info.get('regularMarketPrice'))
            quote['previousClose'] = quote['previousClose'] or _safe_float(info.get('regularMarketPreviousClose'))
            quote['percentChange'] = _safe_float(info.get('regularMarketChangePercent'))
            quote['marketTime'] = _safe_float(info.get('regularMarketTime'))
    except Exception as exc:
        yahoo_provider_failed = True
        app.logger.warning(
            'market_data provider=yfinance operation=index_info ticker=^BSESN '
            'outcome=error error_type=%s message=%s',
            type(exc).__name__,
            str(exc).replace('\n', ' ')[:160]
        )

    if quote['last'] is not None and quote['previousClose'] is not None:
        quote['variation'] = round(quote['last'] - quote['previousClose'], 2)
        if quote['percentChange'] is None and quote['previousClose'] != 0:
            quote['percentChange'] = round((quote['variation'] / quote['previousClose']) * 100, 2)

    return quote


def fetch_index_quote_data():
    index_map = {
        'nifty50': 'NIFTY 50',
        'banknifty': 'NIFTY BANK',
        'finnifty': 'NIFTY FIN SERVICE',
        'sensex': '^BSESN',
        'midcpnifty': 'NIFTY MID SELECT'
    }
    index_data = {}

    for index_id, api_name in index_map.items():
        quote = {}
        started_at = time_module.monotonic()
        if index_id == 'sensex':
            try:
                quote = _fetch_sensex_quote()
            except Exception as exc:
                app.logger.warning(
                    'market_data provider=yfinance operation=index_quote index=%s '
                    'outcome=error error_type=%s message=%s',
                    index_id,
                    type(exc).__name__,
                    str(exc).replace('\n', ' ')[:160]
                )
                quote = {}
        else:
            try:
                quote = get_nse().get_index_quote(api_name) or {}
            except Exception as exc:
                app.logger.warning(
                    'market_data provider=nse operation=index_quote index=%s '
                    'outcome=error error_type=%s elapsed_ms=%d message=%s',
                    index_id,
                    type(exc).__name__,
                    round((time_module.monotonic() - started_at) * 1000),
                    str(exc).replace('\n', ' ')[:160]
                )
                quote = {}

        last = _safe_float(quote.get('last') or quote.get('current_price') or quote.get('previousClose'))
        previous = _safe_float(quote.get('previousClose') or quote.get('prevclose') or quote.get('prev_close') or quote.get('previousDayVal'))
        percent = _safe_float(quote.get('percentChange') or quote.get('percent_change') or quote.get('percentchange') or quote.get('variation'))
        variation = _safe_float(quote.get('variation') or quote.get('change') or quote.get('net_change'))

        if last is not None and previous is not None and variation is None:
            variation = round(last - previous, 2)
        if percent is None and last is not None and previous is not None and previous != 0:
            percent = round((last - previous) / previous * 100, 2)

        outcome = 'success' if last is not None else 'empty'
        log_method = app.logger.info if outcome == 'success' else app.logger.warning
        log_method(
            'market_data provider=%s operation=index_quote index=%s outcome=%s '
            'has_previous=%s has_change=%s elapsed_ms=%d',
            'yfinance' if index_id == 'sensex' else 'nse',
            index_id,
            outcome,
            previous is not None,
            variation is not None,
            round((time_module.monotonic() - started_at) * 1000)
        )

        quote_time = _format_ist_time_from_epoch(
            quote.get('marketTime')
            or quote.get('regularMarketTime')
            or quote.get('timeVal')
            or quote.get('timestamp')
        )

        direction = 'positive' if last is not None and previous is not None and last >= previous else 'negative'
        index_data[index_id] = {
            'last': f"{last:,.2f}" if last is not None else 'N/A',
            'change': f"{variation:+,.2f}" if variation is not None else 'N/A',
            'percent': f"{percent:.2f}" if percent is not None else 'N/A',
            'direction': direction,
            'raw_change': variation,
            'raw_percent': percent,
            'api_time': quote_time
        }

    return index_data


@app.route("/")
def home():
    if (FRONTEND_DIST / 'index.html').is_file():
        return send_from_directory(FRONTEND_DIST, 'index.html')

    theme = request.args.get("theme", "light")
    selected_exchange = normalize_exchange(request.args.get("exchange"))
    trending_stocks = get_trending_stocks()
    market_indices = []

    try:
        live_index_data = get_index_payload_snapshot().get('indices', {})
        index_names = {
            'nifty50': 'NIFTY 50',
            'banknifty': 'BANK NIFTY',
            'finnifty': 'FIN NIFTY',
            'sensex': 'SENSEX',
            'midcpnifty': 'MIDCP NIFTY'
        }
        market_indices = [
            {
                'id': index_id,
                'name': index_names.get(index_id, index_id.upper()),
                'value': index_info.get('last', 'N/A'),
                'change': index_info.get('change', 'N/A'),
                'percent': index_info.get('percent', 'N/A'),
                'direction': index_info.get('direction', 'negative'),
                'updated_at': index_info.get('updated_at', '--')
            }
            for index_id, index_info in live_index_data.items()
        ]
    except Exception:
        market_indices = [
            {'id': 'nifty50', 'name': 'NIFTY 50', 'value': '23,547.75', 'change': '-359.40', 'percent': '-1.50', 'direction': 'down', 'updated_at': '--'},
            {'id': 'banknifty', 'name': 'BANK NIFTY', 'value': '54,239.20', 'change': '-614.65', 'percent': '-1.12', 'direction': 'down', 'updated_at': '--'},
            {'id': 'finnifty', 'name': 'FIN NIFTY', 'value': '25,354.00', 'change': '-398.20', 'percent': '-1.55', 'direction': 'down', 'updated_at': '--'},
            {'id': 'sensex', 'name': 'SENSEX', 'value': '74,775.74', 'change': '-1,092.06', 'percent': '-1.44', 'direction': 'down', 'updated_at': '--'},
            {'id': 'midcpnifty', 'name': 'MIDCP NIFTY', 'value': '14,474.90', 'change': '-231.05', 'percent': '-1.57', 'direction': 'down', 'updated_at': '--'},
        ]

    return render_template(
        "home.html",
        theme=theme,
        trending_stocks=trending_stocks,
        market_indices=market_indices,
        selected_exchange=selected_exchange
    )


@app.route('/assets/<path:filename>')
def frontend_asset(filename):
    return send_from_directory(str(FRONTEND_DIST / 'assets'), filename)


def _build_dashboard_context(symbol, selected_exchange, timeframe, theme='dark'):
    symbol = _normalize_symbol(symbol) or 'RELIANCE'
    selected_exchange = normalize_exchange(selected_exchange)
    timeframe = timeframe if timeframe in TIMEFRAME_LABELS else 'swing'
    requested_exchange = selected_exchange

    add_recent_search(symbol)
    stock_data_list = [
        get_stock_payload_snapshot(symbol, period='1y', preferred_exchange=selected_exchange)
    ]
    stock = stock_data_list[0]
    actual_exchange = normalize_exchange(
        stock.get('stock_profile', {}).get('exchange') or selected_exchange
    )
    exchange_fallback = (
        stock.get('current_price') is not None
        and actual_exchange != requested_exchange
    )
    if exchange_fallback:
        selected_exchange = actual_exchange

    peer_stocks = get_trending_stocks()
    symbol_upper = symbol.upper()
    predictions = {}
    insights = {}

    if stock.get('data_status') == 'unavailable':
        predictions[symbol_upper] = {}
        insights[symbol_upper] = {
            'direction': 'Unavailable',
            'direction_symbol': '—',
            'confidence': None,
            'breakout_confirmation': 'Market data is unavailable.',
            'forecast': 'A forecast cannot be produced without market data.',
            'predicted_next': None,
            'advice': 'AI insights are unavailable until market data can be retrieved.',
            'trailing_stop_pct': None
        }
    else:
        try:
            predictor = get_stock_predictor()
            predictor.train(symbol_upper)
            predictions[symbol_upper] = predictor.predict(symbol_upper)
            insights[symbol_upper] = predictor.get_insights(symbol_upper)
        except Exception as exc:
            app.logger.warning('Predictor error for %s: %s', symbol_upper, exc)
            predictions[symbol_upper] = {}
            insights[symbol_upper] = {
                'direction': 'Data processing',
                'direction_symbol': '⏳',
                'confidence': None,
                'breakout_confirmation': 'Model training in background. Check back soon.',
                'forecast': 'Insufficient historical data for predictions',
                'predicted_next': None,
                'advice': 'Showing latest market data. AI insights will be available after training.',
                'trailing_stop_pct': None
            }

    techno_fundamental = build_techno_fundamental_analysis(
        stock,
        insights[symbol_upper],
        TIMEFRAME_LABELS[timeframe]
    )

    return {
        'symbol': symbol_upper,
        'theme': theme,
        'selected_exchange': selected_exchange,
        'requested_exchange': requested_exchange,
        'timeframe': timeframe,
        'timeframe_labels': TIMEFRAME_LABELS,
        'techno_fundamental': techno_fundamental,
        'exchange_fallback': exchange_fallback,
        'stock_data_list': stock_data_list,
        'predictions': predictions,
        'insights': insights,
        'peer_stocks': peer_stocks
    }


@app.route("/dashboard", methods=["GET", "POST"])
def dashboard():
    if request.method == 'GET' and (FRONTEND_DIST / 'index.html').is_file():
        return send_from_directory(FRONTEND_DIST, 'index.html')

    if request.method == "POST":
        symbol = request.form.get("symbol", "RELIANCE").strip().split(",")[0].strip()
        theme = request.form.get("theme", "dark")
        selected_exchange = normalize_exchange(request.form.get("exchange"))
        timeframe = request.form.get("timeframe", "swing")
    else:
        symbol = request.args.get("symbol", "RELIANCE").strip().split(",")[0].strip()
        theme = request.args.get("theme", "dark")
        selected_exchange = normalize_exchange(request.args.get("exchange"))
        timeframe = request.args.get("timeframe", "swing")

    if not symbol:
        symbol = "RELIANCE"
    context = _build_dashboard_context(symbol, selected_exchange, timeframe, theme)
    return render_template("dashboard.html", **context)


@app.route('/api/home')
def home_data():
    return jsonify(
        selected_exchange=normalize_exchange(request.args.get('exchange')),
        trending_stocks=get_trending_stocks()
    )


@app.route('/api/dashboard')
def dashboard_data():
    symbol = request.args.get('symbol', 'RELIANCE').strip().split(',')[0].strip()
    exchange = normalize_exchange(request.args.get('exchange'))
    timeframe = request.args.get('timeframe', 'swing')

    try:
        context = _build_dashboard_context(symbol, exchange, timeframe)
    except Exception as exc:
        app.logger.exception('Dashboard API failed for %s', symbol or 'RELIANCE')
        return jsonify(error='Unable to load dashboard data', details=str(exc)), 500

    symbol_upper = context['symbol']
    stock = context['stock_data_list'][0]
    return jsonify(
        symbol=symbol_upper,
        selected_exchange=context['selected_exchange'],
        requested_exchange=context['requested_exchange'],
        exchange_fallback=context['exchange_fallback'],
        timeframe=context['timeframe'],
        timeframe_labels=context['timeframe_labels'],
        stock=stock,
        data_status=stock.get('data_status', 'unavailable'),
        data_status_message=stock.get('data_status_message', ''),
        prediction=context['predictions'].get(symbol_upper),
        insight=context['insights'][symbol_upper],
        techno_fundamental=context['techno_fundamental'],
        peer_stocks=context['peer_stocks']
    )

@app.route("/index_data")
def index_data():
    try:
        payload = get_index_payload_snapshot()
    except Exception as e:
        return jsonify(error="Unable to fetch index data", details=str(e)), 500
    response = jsonify(payload)
    response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    response.headers['Pragma'] = 'no-cache'
    response.headers['Expires'] = '0'
    return response


@app.route("/market_status")
def market_status():
    response = jsonify(market_open=is_indian_market_open())
    response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    response.headers['Pragma'] = 'no-cache'
    response.headers['Expires'] = '0'
    return response


@app.route("/exchange_symbols")
def exchange_symbols():
    exchange = normalize_exchange(request.args.get("exchange"))
    symbols = get_exchange_symbols(exchange)
    response = jsonify(exchange=exchange, symbols=symbols)
    response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    response.headers['Pragma'] = 'no-cache'
    response.headers['Expires'] = '0'
    return response


@app.route("/chart_data")
def chart_data():
    symbol = request.args.get("symbol", "RELIANCE").strip().split(",")[0].strip()
    period = request.args.get("period", "1y")
    preferred_exchange = normalize_exchange(request.args.get("exchange"))
    if not symbol:
        symbol = "RELIANCE"
    stock = get_stock_payload_snapshot(symbol, period=period, preferred_exchange=preferred_exchange)
    return jsonify(
        hist_json=stock["hist_json"],
        data_status=stock.get('data_status', 'unknown'),
        data_status_message=stock.get('data_status_message', '')
    )

@app.route("/stock_data")
def stock_data():
    symbol = request.args.get("symbol", "RELIANCE").strip().split(",")[0].strip()
    period = request.args.get("period", "1y")
    preferred_exchange = normalize_exchange(request.args.get("exchange"))
    if not symbol:
        symbol = "RELIANCE"

    try:
        stock = get_stock_payload_snapshot(symbol, period=period, preferred_exchange=preferred_exchange)
    except Exception as e:
        stock = _build_empty_stock_payload(symbol)
        stock['error'] = 'Unable to fetch stock data'
        stock['details'] = str(e)
        stock['data_status_message'] = (
            'Market data providers could not return usable data for this request.'
        )

    return jsonify(stock)

@app.before_request
def log_request_info():
    pass  # Logging disabled for now
    # get_logger().info(f"User requested data for {request.args.get('symbol')}")
    # get_logger().debug(f"Request data: {request.args}")

if __name__ == "__main__":
    # Replace the default Flask server banner with a custom local startup message.
    import os
    import flask.cli
    flask.cli.show_server_banner = lambda *args, **kwargs: None

    if os.environ.get('WERKZEUG_RUN_MAIN') != 'true':
        print("StockSense AI local server starting at http://127.0.0.1:5000")

    app.run(debug=True, host='0.0.0.0', port=5000, use_reloader=False)
# stock_web_app.py
# This file is part of the StockSense AI project.
# It provides a Flask web application to display stock data and predictions.
