import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from flask import Flask

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from account_api import account_api
from account_data import Holding, Portfolio, User, WatchlistItem, db, init_account_storage


class TestAccountAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp_dir = tempfile.TemporaryDirectory()
        database_url = f"sqlite:///{Path(cls.temp_dir.name) / 'accounts.sqlite3'}"
        from stock_web_app import app as main_app

        with patch.dict(os.environ, {'DATABASE_URL': database_url, 'STOCKSENSE_ENV': 'testing'}):
            cls.app = Flask(__name__)
            cls.app.config.update(TESTING=True, SECRET_KEY='test-session-secret')
            init_account_storage(cls.app, session_interface=main_app.session_interface)
        cls.app.register_blueprint(account_api)

    @classmethod
    def tearDownClass(cls):
        with cls.app.app_context():
            db.session.remove()
            db.drop_all()
        cls.temp_dir.cleanup()

    def setUp(self):
        with self.app.app_context():
            db.session.remove()
            db.drop_all()
            db.create_all()
        self.client = self.app.test_client()
        self.csrf = self._fetch_csrf(self.client)

    def _fetch_csrf(self, client):
        response = client.get('/api/auth/csrf')
        self.assertEqual(response.status_code, 200)
        return response.get_json()['csrf_token']

    def _register(self, client, username, password='secure-password-123'):
        csrf = self._fetch_csrf(client)
        response = client.post(
            '/api/auth/register',
            json={'username': username, 'password': password},
            headers={'X-CSRF-Token': csrf},
        )
        if client is self.client and response.status_code == 201:
            self.csrf = self._fetch_csrf(client)
        return response

    def _post(self, path, body):
        return self.client.post(path, json=body, headers={'X-CSRF-Token': self.csrf})

    def _delete(self, path):
        return self.client.delete(path, headers={'X-CSRF-Token': self.csrf})

    def test_authentication_hashes_password_and_requires_csrf(self):
        no_token = self.client.post(
            '/api/auth/register',
            json={'username': 'alice', 'password': 'secure-password-123'},
        )
        self.assertEqual(no_token.status_code, 403)

        registered = self._register(self.client, 'Alice')
        self.assertEqual(registered.status_code, 201)
        self.assertEqual(registered.get_json()['user']['username'], 'alice')
        session_cookie = registered.headers.get('Set-Cookie', '')
        self.assertIn('HttpOnly', session_cookie)
        self.assertIn('SameSite=Lax', session_cookie)

        with self.app.app_context():
            user = User.query.filter_by(username='alice').one()
            self.assertNotEqual(user.password_hash, 'secure-password-123')
            self.assertNotIn('secure-password-123', user.password_hash)

        csrf = self._fetch_csrf(self.client)
        bad_login = self.client.post(
            '/api/auth/login',
            json={'username': 'alice', 'password': 'incorrect-password'},
            headers={'X-CSRF-Token': csrf},
        )
        self.assertEqual(bad_login.status_code, 401)
        self.assertEqual(bad_login.get_json()['error'], 'Username or password is incorrect.')

        login = self.client.post(
            '/api/auth/login',
            json={'username': 'ALICE', 'password': 'secure-password-123'},
            headers={'X-CSRF-Token': csrf},
        )
        self.assertEqual(login.status_code, 200)
        me = self.client.get('/api/auth/me')
        self.assertEqual(me.get_json()['user']['username'], 'alice')
        csrf = self._fetch_csrf(self.client)
        logout = self.client.post('/api/auth/logout', headers={'X-CSRF-Token': csrf})
        self.assertEqual(logout.status_code, 200)
        self.assertIsNone(self.client.get('/api/auth/me').get_json()['user'])
        self.assertEqual(self.client.get('/api/account/portfolios').status_code, 401)

    def test_portfolio_holdings_and_watchlist_support_instrument_types(self):
        self.assertEqual(self.client.get('/api/account/portfolios').status_code, 401)
        self.assertEqual(
            self.client.post('/api/account/portfolios', json={'name': 'Private'}).status_code,
            401,
        )
        self.assertEqual(self._register(self.client, 'alice').status_code, 201)
        portfolio_response = self._post('/api/account/portfolios', {'name': 'Long term'})
        self.assertEqual(portfolio_response.status_code, 201)
        portfolio_id = portfolio_response.get_json()['portfolio']['id']

        for instrument_type, identifier in [
            ('stock', 'M&M'),
            ('etf', 'NIFTYBEES'),
            ('mutual_fund', 'INF123456789'),
        ]:
            watch_response = self._post('/api/account/watchlist', {
                'instrument_type': instrument_type,
                'identifier': identifier,
                'name': f'{instrument_type} instrument',
            })
            self.assertEqual(watch_response.status_code, 201)
            self.assertEqual(watch_response.get_json()['item']['instrument_type'], instrument_type)

        holdings = []
        for instrument_type, identifier in [
            ('stock', 'M&M'),
            ('etf', 'NIFTYBEES'),
            ('mutual_fund', 'INF123456789'),
        ]:
            response = self._post(
                f'/api/account/portfolios/{portfolio_id}/holdings',
                {
                    'instrument_type': instrument_type,
                    'identifier': identifier,
                    'name': f'Synthetic {instrument_type}',
                    'quantity': '12.5',
                    'average_price': None,
                },
            )
            self.assertEqual(response.status_code, 201)
            holdings.append(response.get_json()['holding'])
        self.assertIsNone(holdings[-1]['average_price'])

        duplicate = self._post(
            f'/api/account/portfolios/{portfolio_id}/holdings',
            {
                'instrument_type': 'mutual_fund',
                'identifier': 'INF123456789',
                'name': 'Synthetic mutual fund',
                'quantity': '12.5',
            },
        )
        self.assertEqual(duplicate.status_code, 409)

        portfolio_list = self.client.get('/api/account/portfolios').get_json()['portfolios']
        self.assertEqual([portfolio['name'] for portfolio in portfolio_list], ['Long term'])
        self.assertEqual(len(self.client.get('/api/account/watchlist').get_json()['items']), 3)
        self.assertEqual(
            len(self.client.get(f'/api/account/portfolios/{portfolio_id}/holdings').get_json()['holdings']),
            3,
        )
        watchlist_item = self.client.get('/api/account/watchlist').get_json()['items'][0]
        self.assertEqual(
            self._delete(f"/api/account/watchlist/{watchlist_item['id']}").status_code,
            200,
        )
        for holding in holdings:
            self.assertEqual(
                self._delete(
                    f"/api/account/portfolios/{portfolio_id}/holdings/{holding['id']}"
                ).status_code,
                200,
            )
        renamed = self.client.patch(
            f'/api/account/portfolios/{portfolio_id}',
            json={'name': 'Retirement'},
            headers={'X-CSRF-Token': self.csrf},
        )
        self.assertEqual(renamed.status_code, 200)
        self.assertEqual(renamed.get_json()['portfolio']['name'], 'Retirement')
        cascade_holding = self._post(
            f'/api/account/portfolios/{portfolio_id}/holdings',
            {
                'instrument_type': 'stock',
                'identifier': 'TCS',
                'name': 'Synthetic stock',
                'quantity': '1',
            },
        ).get_json()['holding']
        self.assertEqual(self._delete(f'/api/account/portfolios/{portfolio_id}').status_code, 200)
        self.assertEqual(self.client.get('/api/account/portfolios').get_json()['portfolios'], [])
        with self.app.app_context():
            self.assertIsNone(db.session.get(Holding, cascade_holding['id']))

    def test_records_are_owner_scoped_for_reads_updates_and_deletes(self):
        self.assertEqual(self._register(self.client, 'alice').status_code, 201)
        portfolio_response = self._post('/api/account/portfolios', {'name': 'Private'})
        portfolio_id = portfolio_response.get_json()['portfolio']['id']
        holding_response = self._post(
            f'/api/account/portfolios/{portfolio_id}/holdings',
            {
                'instrument_type': 'stock',
                'identifier': 'TCS',
                'name': 'Tata Consultancy Services',
                'quantity': '3',
            },
        )
        holding_id = holding_response.get_json()['holding']['id']
        watch_response = self._post('/api/account/watchlist', {
            'instrument_type': 'etf',
            'identifier': 'NIFTYBEES',
            'name': 'Nifty ETF',
        })
        watch_id = watch_response.get_json()['item']['id']

        bob = self.app.test_client()
        self.assertEqual(self._register(bob, 'bob').status_code, 201)
        self.assertEqual(bob.get('/api/account/portfolios').get_json()['portfolios'], [])
        self.assertEqual(bob.get('/api/account/watchlist').get_json()['items'], [])
        self.assertEqual(bob.get(f'/api/account/portfolios/{portfolio_id}/holdings').status_code, 404)
        self.assertEqual(
            bob.patch(
                f'/api/account/portfolios/{portfolio_id}',
                json={'name': 'Stolen'},
                headers={'X-CSRF-Token': self._fetch_csrf(bob)},
            ).status_code,
            404,
        )
        self.assertEqual(
            bob.delete(
                f'/api/account/portfolios/{portfolio_id}/holdings/{holding_id}',
                headers={'X-CSRF-Token': self._fetch_csrf(bob)},
            ).status_code,
            404,
        )
        self.assertEqual(
            bob.delete(
                f'/api/account/watchlist/{watch_id}',
                headers={'X-CSRF-Token': self._fetch_csrf(bob)},
            ).status_code,
            404,
        )

        with self.app.app_context():
            self.assertEqual(Portfolio.query.filter_by(id=portfolio_id).one().name, 'Private')
            self.assertEqual(Holding.query.filter_by(id=holding_id).count(), 1)
            self.assertEqual(WatchlistItem.query.filter_by(id=watch_id).count(), 1)

    def test_invalid_portfolios_and_holdings_are_rejected(self):
        self.assertEqual(self._register(self.client, 'alice').status_code, 201)
        self.assertEqual(self._post('/api/account/portfolios', {'name': '  '}).status_code, 400)
        portfolio = self._post('/api/account/portfolios', {'name': 'One'}).get_json()['portfolio']
        invalid_type = self._post(f"/api/account/portfolios/{portfolio['id']}/holdings", {
            'instrument_type': ['stock'],
            'identifier': 'ABC',
            'name': 'Name',
            'quantity': '1',
        })
        self.assertEqual(invalid_type.status_code, 400)
        invalid_quantity = self._post(f"/api/account/portfolios/{portfolio['id']}/holdings", {
            'instrument_type': 'stock',
            'identifier': 'ABC',
            'name': 'Name',
            'quantity': 'NaN',
        })
        self.assertEqual(invalid_quantity.status_code, 400)
        excessive_precision = self._post(f"/api/account/portfolios/{portfolio['id']}/holdings", {
            'instrument_type': 'stock',
            'identifier': 'ABC',
            'name': 'Name',
            'quantity': '0.0000001',
        })
        self.assertEqual(excessive_precision.status_code, 400)


if __name__ == '__main__':
    unittest.main()
