import os
import sys
import threading
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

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

    @patch('stock_web_app._load_nse_symbol_catalog')
    def test_get_exchange_symbols_uses_nse_catalog(self, mock_load_nse_symbol_catalog):
        mock_load_nse_symbol_catalog.return_value = ['RELIANCE', 'TCS']

        symbols = get_exchange_symbols('NSE')

        self.assertEqual(symbols, ['RELIANCE', 'TCS'])
        mock_load_nse_symbol_catalog.assert_called_once()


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
        self.assertTrue(any('NSE quote returned no fields for TCS' in message for message in log_output.output))


if __name__ == '__main__':
    unittest.main()
