import json
import os
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import stock_web_app

from stock_web_app import (
    app,
    normalize_exchange,
    get_exchange_candidates,
    get_exchange_symbols,
    get_stock_data,
    build_techno_fundamental_analysis,
    _build_dynamic_fallback_data,
    get_trending_stocks,
    _canonical_company_name,
    _run_yf_call,
    _build_empty_stock_payload,
    _build_dashboard_context,
    _stock_cache,
    _stock_cache_fetched_at,
    _stock_cache_lock,
    _stock_cache_key,
    _install_nse_fetch_logging,
    _refresh_index_cache_once,
    get_runtime_diagnostics,
    get_stock_payload_snapshot,
    _normalize_income_statements,
    get_company_financials,
    _company_financial_cache,
    _company_financial_cache_lock,
    _company_search_cache,
    _company_search_cache_lock,
)


class TestExchangeSelection(unittest.TestCase):
    def test_nse_symbol_uses_full_canonical_company_name(self):
        self.assertEqual(
            _canonical_company_name('NSE', 'National Stock Exchange of Ind'),
            'National Stock Exchange of India Limited'
        )

    def test_default_exchange_is_nse(self):
        self.assertEqual(normalize_exchange(None), 'NSE')
        self.assertEqual(normalize_exchange(''), 'NSE')
        self.assertEqual(normalize_exchange('nse'), 'NSE')

    def test_candidates_prefer_selected_exchange_and_fallback(self):
        self.assertEqual(get_exchange_candidates('NSE'), ['NSE', 'BSE'])
        self.assertEqual(get_exchange_candidates('BSE'), ['BSE', 'NSE'])
        self.assertEqual(get_exchange_candidates('invalid'), ['NSE', 'BSE'])

    def test_runtime_diagnostics_map_configured_render_region(self):
        with patch.dict(
            os.environ,
            {'RENDER': 'true', 'APP_DEPLOY_REGION': 'singapore'},
            clear=True
        ):
            details = get_runtime_diagnostics()

        self.assertEqual(details['platform'], 'render')
        self.assertEqual(details['region'], 'singapore')
        self.assertEqual(details['country_code'], 'SG')
        self.assertEqual(details['country_source'], 'region_mapping')

    def test_nse_http_diagnostic_logs_status_without_response_body(self):
        response = type(
            'Response',
            (),
            {
                'status_code': 403,
                'headers': {'Content-Type': 'text/html'},
                'content': b'<html>blocked</html>'
            }
        )()
        client = type(
            'NseClient',
            (),
            {'session': type('Session', (), {'fetch': MagicMock(return_value=response)})()}
        )()

        _install_nse_fetch_logging(client)
        with self.assertLogs(app.logger, level='WARNING') as log_output:
            client.session.fetch('https://www.nseindia.com/api/quote-equity?symbol=IREDA')

        self.assertTrue(any('http_status=403' in message for message in log_output.output))
        self.assertTrue(any('content_type=text/html' in message for message in log_output.output))
        self.assertTrue(any('response_bytes=20' in message for message in log_output.output))
        self.assertFalse(any('blocked' in message for message in log_output.output))

    def test_recent_index_snapshot_prevents_duplicate_provider_refresh(self):
        with stock_web_app._index_cache_lock:
            previous_cache = dict(stock_web_app._index_cache)
            previous_updated_at = stock_web_app._index_cache_updated_monotonic
            stock_web_app._index_cache.update({
                'market_open': True,
                'indices': {'nifty50': {'last': '1.00'}},
                'server_time': 'test'
            })
            stock_web_app._index_cache_updated_monotonic = time.monotonic()

        try:
            with patch('stock_web_app.is_indian_market_open', return_value=True), \
                 patch('stock_web_app.fetch_index_quote_data') as fetch_indices:
                result = _refresh_index_cache_once()

            fetch_indices.assert_not_called()
            self.assertEqual(result['indices']['nifty50']['last'], '1.00')
        finally:
            with stock_web_app._index_cache_lock:
                stock_web_app._index_cache.clear()
                stock_web_app._index_cache.update(previous_cache)
                stock_web_app._index_cache_updated_monotonic = previous_updated_at

    @patch('stock_web_app._load_nse_symbol_catalog')
    def test_get_exchange_symbols_uses_nse_catalog(self, mock_load_nse_symbol_catalog):
        mock_load_nse_symbol_catalog.return_value = ['RELIANCE', 'TCS']

        symbols = get_exchange_symbols('NSE')

        self.assertEqual(symbols, ['RELIANCE', 'TCS'])
        mock_load_nse_symbol_catalog.assert_called_once()


class TestCompanySearch(unittest.TestCase):
    def setUp(self):
        with _company_search_cache_lock:
            _company_search_cache.clear()
        app.config['TESTING'] = True

    def test_company_name_search_returns_exchange_ticker_and_caches_results(self):
        search_result = MagicMock()
        search_result.quotes = [
            {
                'symbol': 'JNPR.NS',
                'longname': 'Juniper Green Energy Limited',
                'shortname': 'JUNIPER GREEN ENERGY LTD',
            },
            {
                'symbol': 'JNPR.BO',
                'longname': 'Juniper Green Energy Limited',
            },
            {
                'symbol': 'UNRELATED.L',
                'longname': 'Unrelated plc',
            },
        ]
        with patch('yfinance.Search', return_value=search_result) as yahoo_search:
            client = app.test_client()
            response = client.get(
                '/api/company-search?query=JUNIPER%20GREEN%20ENERGY%20LTD&exchange=NSE'
            )
            repeated_response = client.get(
                '/api/company-search?query=JUNIPER%20GREEN%20ENERGY%20LTD&exchange=NSE'
            )

        payload = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload['source'], 'Yahoo Finance search')
        self.assertEqual(payload['companies'], [{
            'symbol': 'JNPR',
            'name': 'Juniper Green Energy Limited',
            'exchange': 'NSE',
        }])
        self.assertEqual(repeated_response.get_json()['companies'], payload['companies'])
        yahoo_search.assert_called_once_with(
            'JUNIPER GREEN ENERGY LTD',
            max_results=10,
            news_count=0,
            lists_count=0,
            timeout=10,
            raise_errors=True,
        )

    def test_company_name_search_validates_query_and_reports_provider_failure(self):
        with patch('yfinance.Search') as yahoo_search:
            short_query = app.test_client().get('/api/company-search?query=A')
        self.assertEqual(short_query.status_code, 400)
        yahoo_search.assert_not_called()

        with patch('yfinance.Search', side_effect=RuntimeError('provider unavailable')):
            failed_response = app.test_client().get('/api/company-search?query=JUNIPER')
        self.assertEqual(failed_response.status_code, 502)
        self.assertIn('temporarily unavailable', failed_response.get_json()['error'])


class TestTechnoFundamentalAnalysis(unittest.TestCase):
    def test_calculates_indicators_and_trade_levels(self):
        hist = [
            {
                'Date': f'2026-01-{index + 1:02d}',
                'Close': 100 + index,
                'High': 101 + index,
                'Low': 99 + index,
                'Volume': 1000 + (index % 5) * 100,
            }
            for index in range(220)
        ]
        stock = {
            'hist_json': hist,
            'current_price': 319.0,
            'company_essentials': {
                'market_cap': '₹ 10,000 Cr.',
                'pe_ratio': 25,
                'pb_ratio': 3,
                'roe': '15 %',
                'roce': '18 %',
                'promoter_holding': '50 %',
                'debt': '₹ 100 Cr.',
                'sales_growth': 'N/A',
                'profit_growth': 'N/A',
            },
        }

        result = build_techno_fundamental_analysis(
            stock,
            {'direction': 'Upside', 'chart_pattern': 'Moving Average Breakout'},
            'Swing trade (2–8 weeks)',
        )

        self.assertIsNotNone(result['dma20'])
        self.assertIsNotNone(result['dma50'])
        self.assertIsNotNone(result['dma200'])
        self.assertIsNotNone(result['rsi'])
        self.assertIsNotNone(result['support'])
        self.assertIsNotNone(result['resistance'])
        self.assertIsNotNone(result['stop_loss'])
        self.assertIsNotNone(result['target1'])
        self.assertIsNotNone(result['target2'])


class TestTrendingCompanyName(unittest.TestCase):
    @patch('stock_web_app._search_store', {
        'NSE': {
            'fallback': {
                'name': 'National Stock Exchange of Ind',
                'sector': None,
                'price': '2322.85',
                'change': '0.09',
            }
        }
    })
    def test_nse_company_name_uses_full_canonical_name(self):
        fallback = _build_dynamic_fallback_data(['NSE'])

        self.assertEqual(fallback['NSE']['name'], 'National Stock Exchange of India Limited')
        self.assertEqual(fallback['NSE']['sector'], 'Financial Services')

    def test_live_trending_entry_uses_full_nse_name(self):
        live_payload = {
            'current_price': 2322.85,
            'price_change_percent': 0.0009,
            'value_updated_at': 'Today',
            'stock_profile': {
                'company_name': 'National Stock Exchange of Ind',
                'sector': None,
            },
        }
        with patch('stock_web_app.get_top_searched_symbols', return_value=['NSE']), \
             patch('stock_web_app.get_stock_payload_snapshot', return_value=live_payload), \
             patch('stock_web_app._update_fallback_snapshot'):
            trending = get_trending_stocks()

        self.assertEqual(trending[0]['name'], 'National Stock Exchange of India Limited')
        self.assertEqual(trending[0]['sector'], 'Financial Services')


class TestDashboardExchangeFallback(unittest.TestCase):
    def test_dashboard_switches_to_exchange_with_available_quote(self):
        app.config['TESTING'] = True
        predictor = MagicMock()
        predictor.get_insights.return_value = {
            'direction': 'Neutral',
            'direction_symbol': '→',
            'confidence': None,
            'breakout_confirmation': 'No breakout detected',
            'forecast': 'Forecast unavailable',
            'predicted_next': None,
            'advice': 'No advice available',
            'trailing_stop_pct': None,
        }
        predictor.predict.return_value = {'predicted_price': 123.0}
        stock = {
            'symbol': 'TEST',
            'hist_json': [],
            'current_price': 123.0,
            'previous_close': 122.0,
            'price_change': 1.0,
            'price_change_percent': 1 / 122,
            'market_time': 'Today',
            'value_updated_at': 'Today',
            'price_summary': {
                'today_high': 'N/A',
                'today_low': 'N/A',
                'week_high': 'N/A',
                'week_low': 'N/A',
            },
            'company_essentials': {
                'market_cap': 'N/A',
                'enterprise_value': 'N/A',
                'no_of_shares': 'N/A',
                'pe_ratio': 'N/A',
                'pb_ratio': 'N/A',
                'book_value': 'N/A',
                'cash': 'N/A',
                'promoter_holding': 'N/A',
                'debt': 'N/A',
                'eps': 'N/A',
            },
            'stock_profile': {
                'company_name': 'Test Company',
                'website': '',
                'exchange': 'BSE',
                'market_state': 'CLOSED',
                'summary': '',
            },
        }

        for requested_exchange, actual_exchange in [('NSE', 'BSE'), ('BSE', 'NSE')]:
            with self.subTest(requested_exchange=requested_exchange):
                stock['stock_profile']['exchange'] = actual_exchange
                with patch('stock_web_app.add_recent_search'), \
                     patch('stock_web_app.FRONTEND_DIST', Path('/missing-frontend-build')), \
                     patch('stock_web_app.get_stock_payload_snapshot', return_value=stock), \
                     patch('stock_web_app.get_trending_stocks', return_value=[]), \
                     patch('stock_web_app.get_stock_predictor', return_value=predictor):
                    client = app.test_client()
                    response = client.get(
                        f'/api/dashboard?symbol=TEST&exchange={requested_exchange}'
                    )
                    legacy_response = client.get(
                        f'/dashboard?symbol=TEST&exchange={requested_exchange}'
                    )

                payload = response.get_json()
                self.assertEqual(response.status_code, 200)
                self.assertEqual(payload['symbol'], 'TEST')
                self.assertEqual(payload['requested_exchange'], requested_exchange)
                self.assertEqual(payload['selected_exchange'], actual_exchange)
                self.assertTrue(payload['exchange_fallback'])
                self.assertEqual(payload['stock']['stock_profile']['exchange'], actual_exchange)
                legacy_html = legacy_response.get_data(as_text=True)
                self.assertEqual(legacy_response.status_code, 200)
                self.assertIn('Test Company', legacy_html)
                self.assertIn(
                    f'No quote found on {requested_exchange} for TEST; switched to {actual_exchange}.',
                    legacy_html
                )


class TestStockPriceFallback(unittest.TestCase):
    @patch('stock_web_app.get_nse')
    @patch('yahooquery.Ticker')
    @patch('yfinance.Ticker')
    def test_missing_history_close_is_json_null_in_company_research(
        self,
        mock_yfinance_ticker,
        _mock_yahooquery_ticker,
        mock_get_nse
    ):
        import pandas as pd

        history = pd.DataFrame(
            {'Close': [100.0, float('nan')], 'Volume': [100, 200]},
            index=pd.to_datetime(['2026-12-10', '2026-12-11'])
        )
        history.index.name = 'Date'
        mock_yfinance_ticker.return_value.history.return_value = history
        mock_yfinance_ticker.return_value.info = {}
        mock_get_nse.return_value.get_quote.return_value = {}

        result = get_stock_data('NANPRICE')
        self.assertIsNone(result['hist_json'][-1]['Close'])

        with patch('stock_web_app.get_stock_payload_snapshot', return_value=result), \
             patch('stock_web_app.get_company_financials', return_value={
                 'status': 'unavailable',
                 'source': None,
             }):
            response = app.test_client().get('/api/company?symbol=NANPRICE&exchange=NSE')

        self.assertEqual(response.status_code, 200)
        payload = json.loads(
            response.get_data(as_text=True),
            parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)),
        )
        self.assertIsNone(payload['stock']['hist_json'][-1]['Close'])

    def test_yfinance_calls_do_not_redirect_stderr_between_threads(self):
        original_stderr = sys.stderr
        first_entered = threading.Event()
        second_entered = threading.Event()
        release_first = threading.Event()
        release_second = threading.Event()
        first_finished = threading.Event()
        second_finished = threading.Event()
        errors = []

        def wait_for_release(release, entered):
            entered.set()
            if not release.wait(timeout=5):
                raise TimeoutError('Timed out waiting to release yfinance call')

        def invoke(release, entered, finished):
            try:
                _run_yf_call(wait_for_release, release, entered)
            except Exception as exc:
                errors.append(exc)
            finally:
                finished.set()

        first = threading.Thread(
            target=invoke,
            args=(release_first, first_entered, first_finished)
        )
        second = threading.Thread(
            target=invoke,
            args=(release_second, second_entered, second_finished)
        )
        with patch.dict(os.environ, {'STOCKSENSE_ENV': 'production'}):
            try:
                first.start()
                second.start()
                self.assertTrue(first_entered.wait(timeout=5))
                self.assertTrue(second_entered.wait(timeout=5))
                release_first.set()
                self.assertTrue(first_finished.wait(timeout=5))
                release_second.set()
                self.assertTrue(second_finished.wait(timeout=5))
                self.assertFalse(errors)
                self.assertIs(sys.stderr, original_stderr)
            finally:
                release_first.set()
                release_second.set()
                first.join(timeout=5)
                second.join(timeout=5)
                sys.stderr = original_stderr

    @patch('stock_web_app.get_nse')
    @patch('yahooquery.Ticker')
    @patch('yfinance.Ticker')
    def test_uses_latest_chart_close_when_quote_metadata_is_missing(
        self,
        mock_yfinance_ticker,
        _mock_yahooquery_ticker,
        mock_get_nse
    ):
        import pandas as pd

        history = pd.DataFrame(
            {'Close': [2540.0, 2546.0], 'Volume': [100, 200]},
            index=pd.to_datetime(['2026-12-04 15:20', '2026-12-04 15:25'])
        )
        history.index.name = 'Datetime'
        mock_ticker = mock_yfinance_ticker.return_value
        mock_ticker.history.return_value = history
        mock_ticker.info = {}
        mock_get_nse.return_value.get_quote.return_value = {}

        with self.assertLogs(app.logger, level='WARNING') as log_output:
            result = get_stock_data('TCS', period='1d')

        self.assertEqual(result['current_price'], 2546.0)
        self.assertIsNone(result['previous_close'])
        self.assertIsNone(result['price_change'])
        self.assertTrue(any('yfinance info returned no fields for TCS.NS' in message for message in log_output.output))
        self.assertTrue(any('Yahooquery metadata for TCS.NS' in message for message in log_output.output))
        self.assertTrue(any(
            'provider=nse operation=quote symbol=TCS outcome=empty' in message
            for message in log_output.output
        ))
        self.assertEqual(result['data_status'], 'partial')
        self.assertEqual(result['quote_status'], 'historical')

    @patch('stock_web_app.get_nse')
    @patch('yahooquery.Ticker')
    @patch('yfinance.Ticker')
    def test_reads_bundled_yahooquery_modules(self, mock_yfinance_ticker, mock_yahooquery_ticker, mock_get_nse):
        import pandas as pd

        history = pd.DataFrame(
            {'Close': [100.0, 101.0], 'Volume': [100, 200]},
            index=pd.to_datetime(['2026-12-03', '2026-12-04'])
        )
        history.index.name = 'Date'
        mock_yfinance_ticker.return_value.history.return_value = history
        mock_yfinance_ticker.return_value.info = {}
        mock_yahooquery_ticker.return_value.get_modules.return_value = {
            'IREDA.NS': {
                'summaryProfile': {
                    'sectorDisp': 'Financial Services',
                    'industryDisp': 'Finance',
                    'longBusinessSummary': 'Indian renewable energy lender.'
                },
                'summaryDetail': {'trailingPE': 20.0},
                'financialData': {'returnOnEquity': 0.12},
                'price': {
                    'regularMarketPrice': 102.0,
                    'regularMarketPreviousClose': 101.0
                },
                'quoteType': {'longName': 'IREDA Limited'}
            }
        }
        mock_get_nse.return_value.get_quote.return_value = {}

        result = get_stock_data('IREDA', preferred_exchange='NSE')

        self.assertEqual(result['data_status'], 'available')
        self.assertEqual(result['quote_status'], 'provider')
        self.assertEqual(result['current_price'], 102.0)
        self.assertEqual(result['stock_profile']['company_name'], 'IREDA Limited')
        self.assertEqual(result['company_essentials']['roe'], '12.00 %')
        mock_yahooquery_ticker.return_value.get_modules.assert_called_once()

    def test_provider_errors_and_malformed_nse_response_return_unavailable(self):
        provider_errors = (
            TimeoutError('request timed out'),
            RuntimeError('HTTP 429 Too Many Requests'),
            RuntimeError('HTTP 401 Invalid Crumb')
        )
        for provider_error in provider_errors:
            with self.subTest(error=str(provider_error)):
                with patch('stock_web_app.get_exchange_candidates', return_value=['NSE', 'BSE']), \
                     patch('stock_web_app.get_nse') as mock_get_nse, \
                     patch('yahooquery.Ticker') as mock_yahooquery_ticker, \
                     patch('yfinance.Ticker') as mock_yfinance_ticker:
                    mock_yfinance_ticker.return_value.history.side_effect = provider_error
                    mock_yfinance_ticker.return_value.info = {}
                    mock_get_nse.return_value.get_quote.side_effect = json.JSONDecodeError(
                        'No JSON object could be decoded',
                        '',
                        0
                    )

                    with self.assertLogs(app.logger, level='WARNING') as log_output:
                        result = get_stock_data('IREDA')

                self.assertEqual(result['data_status'], 'unavailable')
                self.assertEqual(result['quote_status'], 'unavailable')
                self.assertIsNone(result['current_price'])
                self.assertEqual(result['hist_json'], [])
                self.assertEqual(mock_yfinance_ticker.return_value.history.call_count, 1)
                self.assertEqual(mock_yahooquery_ticker.return_value.get_modules.call_count, 0)
                self.assertEqual(mock_yfinance_ticker.call_count, 1)
                self.assertEqual(mock_yahooquery_ticker.call_count, 0)
                self.assertEqual(mock_get_nse.return_value.get_quote.call_count, 1)
                self.assertTrue(any(str(provider_error) in message for message in log_output.output))
                self.assertTrue(any('JSONDecodeError' in message for message in log_output.output))

    def test_yahooquery_rate_limit_does_not_retry_other_exchange(self):
        import pandas as pd

        history = pd.DataFrame(
            columns=['Close', 'Volume'],
            index=pd.DatetimeIndex([], name='Date')
        )
        with patch('stock_web_app.get_exchange_candidates', return_value=['NSE', 'BSE']), \
             patch('stock_web_app.get_nse') as mock_get_nse, \
             patch('yahooquery.Ticker') as mock_yahooquery_ticker, \
             patch('yfinance.Ticker') as mock_yfinance_ticker:
            mock_yfinance_ticker.return_value.history.return_value = history
            mock_yfinance_ticker.return_value.info = {}
            mock_yahooquery_ticker.return_value.get_modules.side_effect = RuntimeError(
                'HTTP 429 Too Many Requests'
            )
            mock_get_nse.return_value.get_quote.return_value = {}

            with self.assertLogs(app.logger, level='WARNING') as log_output:
                result = get_stock_data('IREDA')

        self.assertEqual(result['data_status'], 'unavailable')
        self.assertEqual(mock_yfinance_ticker.call_count, 1)
        self.assertEqual(mock_yahooquery_ticker.call_count, 1)
        self.assertEqual(mock_get_nse.return_value.get_quote.call_count, 1)
        self.assertTrue(any('HTTP 429 Too Many Requests' in message for message in log_output.output))

    def test_failed_refresh_preserves_cached_price_and_is_throttled(self):
        key = _stock_cache_key('CACHEFIX', '1y')
        with _stock_cache_lock:
            previous_cache = _stock_cache.pop(key, None)
            previous_fetched_at = _stock_cache_fetched_at.pop(key, None)

        cached = _build_empty_stock_payload('CACHEFIX')
        cached.update({
            'data_status': 'available',
            'data_status_message': 'Provider data available.',
            'current_price': 125.5,
            'quote_status': 'provider',
            'hist_json': [{'Date': '2026-01-01', 'Close': 125.5, 'Volume': 100}],
            'value_updated_at': '2026-01-01',
            'stock_profile': {
                **cached['stock_profile'],
                'company_name': 'Cache Test Ltd'
            }
        })
        with _stock_cache_lock:
            _stock_cache[key] = cached
            _stock_cache_fetched_at[key] = time.monotonic() - 61

        try:
            with patch('stock_web_app.get_stock_data', return_value=_build_empty_stock_payload('CACHEFIX')) as fetch:
                first = get_stock_payload_snapshot('CACHEFIX')
                second = get_stock_payload_snapshot('CACHEFIX')

            self.assertEqual(fetch.call_count, 1)
            self.assertEqual(first['data_status'], 'stale')
            self.assertEqual(second['data_status'], 'stale')
            self.assertEqual(first['current_price'], 125.5)
            self.assertEqual(second['current_price'], 125.5)
            self.assertEqual(first['quote_status'], 'provider')
            self.assertIn('cached values', first['data_status_message'])
        finally:
            with _stock_cache_lock:
                _stock_cache.pop(key, None)
                _stock_cache_fetched_at.pop(key, None)
                if previous_cache is not None:
                    _stock_cache[key] = previous_cache
                if previous_fetched_at is not None:
                    _stock_cache_fetched_at[key] = previous_fetched_at

    def test_concurrent_snapshot_requests_share_one_refresh(self):
        key = _stock_cache_key('SINGLEFLIGHT', '1y')
        with _stock_cache_lock:
            previous_cache = _stock_cache.pop(key, None)
            previous_fetched_at = _stock_cache_fetched_at.pop(key, None)
        fetch_started = threading.Event()
        second_started = threading.Event()
        release_fetch = threading.Event()
        fetch_calls = []
        results = []

        def delayed_fetch(symbol, period, preferred_exchange):
            fetch_calls.append((symbol, period, preferred_exchange))
            fetch_started.set()
            if not release_fetch.wait(timeout=5):
                raise TimeoutError('Timed out waiting to release mocked fetch')
            payload = _build_empty_stock_payload(symbol)
            payload.update({
                'data_status': 'partial',
                'current_price': 10.0,
                'quote_status': 'historical',
                'hist_json': [{'Date': '2026-01-01', 'Close': 10.0, 'Volume': 1}]
            })
            return payload

        def request_snapshot(is_second=False):
            if is_second:
                second_started.set()
            results.append(get_stock_payload_snapshot('SINGLEFLIGHT'))

        first = threading.Thread(target=request_snapshot)
        second = threading.Thread(target=request_snapshot, kwargs={'is_second': True})
        try:
            with patch('stock_web_app.get_stock_data', side_effect=delayed_fetch):
                first.start()
                self.assertTrue(fetch_started.wait(timeout=5))
                second.start()
                self.assertTrue(second_started.wait(timeout=5))
                release_fetch.set()
                first.join(timeout=5)
                second.join(timeout=5)

            self.assertFalse(first.is_alive())
            self.assertFalse(second.is_alive())
            self.assertEqual(len(fetch_calls), 1)
            self.assertEqual(len(results), 2)
            self.assertEqual([result['current_price'] for result in results], [10.0, 10.0])
        finally:
            release_fetch.set()
            first.join(timeout=5)
            second.join(timeout=5)
            with _stock_cache_lock:
                _stock_cache.pop(key, None)
                _stock_cache_fetched_at.pop(key, None)
                if previous_cache is not None:
                    _stock_cache[key] = previous_cache
                if previous_fetched_at is not None:
                    _stock_cache_fetched_at[key] = previous_fetched_at


class TestUnavailableDashboardData(unittest.TestCase):
    def test_dashboard_skips_predictions_without_market_data(self):
        stock = _build_empty_stock_payload('IREDA')
        with patch('stock_web_app.add_recent_search'), \
             patch('stock_web_app.get_stock_payload_snapshot', return_value=stock), \
             patch('stock_web_app.get_trending_stocks', return_value=[]), \
             patch('stock_web_app.get_stock_predictor') as predictor:
            context = _build_dashboard_context('IREDA', 'NSE', 'swing')

        predictor.assert_not_called()
        self.assertEqual(context['insights']['IREDA']['direction'], 'Unavailable')
        self.assertEqual(context['predictions']['IREDA'], {})
        self.assertEqual(context['techno_fundamental']['decision'], 'DATA UNAVAILABLE')
        self.assertIsNone(context['techno_fundamental']['target1'])

    def test_dashboard_api_exposes_provider_unavailable_status(self):
        app.config['TESTING'] = True
        stock = _build_empty_stock_payload('IREDA')
        context = {
            'symbol': 'IREDA',
            'selected_exchange': 'NSE',
            'requested_exchange': 'NSE',
            'exchange_fallback': False,
            'timeframe': 'swing',
            'timeframe_labels': {'swing': 'Swing trade (2–8 weeks)'},
            'stock_data_list': [stock],
            'predictions': {'IREDA': {}},
            'insights': {'IREDA': {'direction': 'Unavailable'}},
            'techno_fundamental': {},
            'peer_stocks': []
        }

        with patch('stock_web_app._build_dashboard_context', return_value=context):
            response = app.test_client().get('/api/dashboard?symbol=IREDA')

        payload = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload['data_status'], 'unavailable')
        self.assertEqual(payload['stock']['data_status'], 'unavailable')
        self.assertIn('No price', payload['data_status_message'])

    def test_stock_data_endpoint_keeps_unavailable_status_in_success_shape(self):
        app.config['TESTING'] = True
        stock = _build_empty_stock_payload('IREDA')

        with patch('stock_web_app.get_stock_payload_snapshot', return_value=stock):
            response = app.test_client().get('/stock_data?symbol=IREDA')

        payload = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload['data_status'], 'unavailable')
        self.assertIsNone(payload['error'])


class TestCompanyResearchData(unittest.TestCase):
    def test_company_financial_adapter_normalizes_and_caches_provider_rows(self):
        symbol = 'FINADAPTERTEST'
        cache_key = f'{symbol}.NS'
        with _company_financial_cache_lock:
            _company_financial_cache.pop(cache_key, None)
        provider_result = {
            cache_key: {
                'incomeStatementHistory': {
                    'incomeStatementHistory': [{
                        'endDate': '2025-03-31',
                        'totalRevenue': 500,
                        'netIncome': 25,
                    }]
                },
                'incomeStatementHistoryQuarterly': {
                    'incomeStatementHistory': [{
                        'endDate': '2025-09-30',
                        'totalRevenue': 150,
                        'netIncome': 10,
                    }]
                }
            }
        }
        with patch('yahooquery.Ticker') as mock_ticker:
            mock_ticker.return_value.get_modules.return_value = provider_result
            annual, quarterly = (
                get_company_financials(symbol)['annual'],
                get_company_financials(symbol)['quarterly']
            )

        self.assertEqual(annual[0]['revenue'], 500)
        self.assertEqual(quarterly[0]['net_profit'], 10)
        mock_ticker.return_value.get_modules.assert_called_once()

    def test_company_financial_provider_failure_returns_cached_unavailable_shape(self):
        symbol = 'FINFAILTEST'
        cache_key = f'{symbol}.NS'
        with _company_financial_cache_lock:
            _company_financial_cache.pop(cache_key, None)
        with patch('yahooquery.Ticker') as mock_ticker:
            mock_ticker.return_value.get_modules.side_effect = RuntimeError('HTTP 429')
            with self.assertLogs(app.logger, level='WARNING'):
                first = get_company_financials(symbol)
                second = get_company_financials(symbol)

        self.assertEqual(first['status'], 'unavailable')
        self.assertEqual(first, second)
        self.assertEqual(first['annual'], [])
        mock_ticker.return_value.get_modules.assert_called_once()

    def test_company_page_requires_built_react_assets_when_not_using_vite(self):
        app.config['TESTING'] = True
        with patch('stock_web_app.FRONTEND_DIST', Path('/missing-company-build')):
            response = app.test_client().get('/company?symbol=AMBER')

        self.assertEqual(response.status_code, 503)
        self.assertIn('npm run build', response.get_json()['error'])

    def test_income_statement_normalization_preserves_missing_values_and_calculates_growth(self):
        financials = _normalize_income_statements({
            'incomeStatementHistory': {
                'incomeStatementHistory': [
                    {
                        'endDate': '2024-03-31',
                        'totalRevenue': {'raw': 1000},
                        'totalOperatingExpenses': {'raw': 800},
                        'operatingIncome': {'raw': 100},
                        'netIncome': {'raw': 50},
                    },
                    {
                        'endDate': '2025-03-31',
                        'totalRevenue': {'raw': 1200},
                        'costOfRevenue': 0,
                        'grossProfit': 0,
                        'totalOperatingExpenses': 0,
                        'ebit': 0,
                        'netIncome': {'raw': 90},
                        'dilutedEPS': {'raw': 4.5},
                    },
                ]
            },
            'incomeStatementHistoryQuarterly': {
                'incomeStatementHistory': [
                    {
                        'endDate': '2024-09-30',
                        'totalRevenue': {'raw': 250},
                        'netIncome': {'raw': 20},
                    },
                    {
                        'endDate': '2025-09-30',
                        'totalRevenue': {'raw': 300},
                        'netIncome': {'raw': 30},
                    },
                ]
            }
        })

        self.assertEqual(financials['status'], 'available')
        self.assertEqual(financials['currency'], 'INR')
        annual = financials['annual'][0]
        self.assertEqual(annual['period_end'], '2025-03-31')
        self.assertEqual(annual['revenue'], 1200)
        self.assertEqual(annual['revenue_yoy'], 20)
        self.assertIsNone(annual['operating_margin'])
        self.assertIsNone(annual['operating_profit'])
        self.assertEqual(annual['net_margin'], 7.5)
        self.assertIsNone(annual['expenses'])
        self.assertEqual(annual['eps'], 4.5)
        prior_annual = financials['annual'][1]
        self.assertEqual(prior_annual['operating_margin'], 10)
        self.assertEqual(prior_annual['expenses'], 800)
        self.assertEqual(financials['quarterly'][0]['net_profit_yoy'], 50)

    def test_company_api_returns_company_data_and_explicit_unavailable_sections(self):
        app.config['TESTING'] = True
        stock = _build_empty_stock_payload('AMBER')
        stock.update({
            'current_price': 7200.0,
            'price_change': 100.0,
            'price_change_percent': 100 / 7100,
            'data_status': 'available',
            'data_status_message': 'Provider data available.',
            'data_sources': ['Yahoo Finance historical prices'],
            'data_updated_at': '2026-12-08 15:00 IST',
            'value_updated_at': '2026-12-08 15:00 IST',
            'stock_profile': {
                **stock['stock_profile'],
                'company_name': 'Amber Enterprises India Limited',
                'exchange': 'NSE',
                'sector': 'Industrials',
                'industry': 'Electrical Equipment',
                'website': 'https://example.invalid',
            }
        })
        financials = {
            'status': 'available',
            'source': 'Yahooquery financial statements',
            'currency': 'INR',
            'unit': 'as reported by provider',
            'as_of': '2025-03-31',
            'annual': [{'period_end': '2025-03-31', 'revenue': 100}],
            'quarterly': [],
            'message': '',
        }
        with patch('stock_web_app.get_stock_payload_snapshot', return_value=stock), \
             patch('stock_web_app.get_company_financials', return_value=financials) as get_financials:
            response = app.test_client().get('/api/company?symbol=AMBER&exchange=NSE')

        payload = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload['company_profile']['company_name'], 'Amber Enterprises India Limited')
        self.assertEqual(payload['financials']['annual'][0]['revenue'], 100)
        self.assertEqual(payload['data_status'], 'available')
        self.assertEqual(payload['data_updated_at'], '2026-12-08 15:00 IST')
        self.assertEqual(payload['shareholding']['status'], 'unavailable')
        self.assertEqual(payload['peers']['status'], 'unavailable')
        self.assertEqual(payload['related_activity']['status'], 'unavailable')
        self.assertIn('Yahooquery financial statements', payload['data_sources'])
        get_financials.assert_called_once_with('AMBER', 'NSE', 'INR')

    def test_company_api_keeps_stale_status_and_survives_snapshot_errors(self):
        app.config['TESTING'] = True
        stale = _build_empty_stock_payload('AMBER')
        stale.update({
            'data_status': 'stale',
            'data_status_message': 'Showing cached data.',
            'data_checked_at': '2026-12-08 15:05 IST'
        })
        with patch('stock_web_app.get_stock_payload_snapshot', return_value=stale), \
             patch('stock_web_app.get_company_financials', return_value={
                 'status': 'unavailable', 'source': None, 'currency': 'INR',
                 'as_of': None, 'annual': [], 'quarterly': [], 'message': 'No statements.'
             }):
            stale_response = app.test_client().get('/api/company?symbol=AMBER')

        self.assertEqual(stale_response.get_json()['data_status'], 'stale')
        self.assertEqual(stale_response.get_json()['data_checked_at'], '2026-12-08 15:05 IST')

        with patch('stock_web_app.get_stock_payload_snapshot', side_effect=RuntimeError('provider failed')), \
             patch('stock_web_app.get_company_financials', return_value={
                 'status': 'unavailable', 'source': None, 'currency': 'INR',
                 'as_of': None, 'annual': [], 'quarterly': [], 'message': 'No statements.'
             }):
            unavailable_response = app.test_client().get('/api/company?symbol=AMBER')

        unavailable = unavailable_response.get_json()
        self.assertEqual(unavailable_response.status_code, 200)
        self.assertEqual(unavailable['data_status'], 'unavailable')
        self.assertIsNone(unavailable['stock']['current_price'])
        self.assertEqual(unavailable['financials']['status'], 'unavailable')


if __name__ == '__main__':
    unittest.main()
