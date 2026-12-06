import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from stock_web_app import (
    normalize_exchange,
    get_exchange_candidates,
    get_exchange_symbols,
    build_techno_fundamental_analysis,
    _build_dynamic_fallback_data,
    get_trending_stocks,
)


class TestExchangeSelection(unittest.TestCase):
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


if __name__ == '__main__':
    unittest.main()
