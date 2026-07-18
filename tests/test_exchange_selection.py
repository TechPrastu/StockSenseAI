import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from stock_web_app import normalize_exchange, get_exchange_candidates, get_exchange_symbols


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


if __name__ == '__main__':
    unittest.main()
