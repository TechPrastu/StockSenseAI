import hmac
import re
import secrets
from datetime import date
from decimal import Decimal, InvalidOperation
from functools import wraps

from flask import Blueprint, current_app, jsonify, request, session
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from account_data import Holding, Portfolio, User, WatchlistItem, db


account_api = Blueprint('account_api', __name__, url_prefix='/api')
INSTRUMENT_TYPES = {'stock', 'etf', 'mutual_fund'}
USERNAME_PATTERN = re.compile(r'^[a-z0-9_]{3,40}$')
IDENTIFIER_PATTERN = re.compile(r'^[A-Z0-9._:&-]{1,80}$')


def _error(message, status):
    return jsonify(error=message), status


def _require_authenticated(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        user_id = session.get('user_id')
        if not isinstance(user_id, int) or db.session.get(User, user_id) is None:
            session.clear()
            return _error('Sign in is required to access this resource.', 401)
        return view(*args, **kwargs)

    return wrapped


@account_api.before_request
def enforce_account_security():
    if not current_app.config.get('ACCOUNT_STORAGE_READY'):
        return _error('Private account features require a configured durable PostgreSQL database.', 503)

    if request.path.startswith('/api/account/') and not session.get('user_id'):
        return _error('Sign in is required to access this resource.', 401)

    if request.method in {'POST', 'PATCH', 'PUT', 'DELETE'}:
        expected = session.get('csrf_token', '')
        supplied = request.headers.get('X-CSRF-Token', '')
        if not expected or not supplied or not hmac.compare_digest(
            expected.encode('utf-8'),
            supplied.encode('utf-8'),
        ):
            return _error('Invalid or missing CSRF token. Refresh and try again.', 403)
    return None


def _payload():
    body = request.get_json(silent=True)
    return body if isinstance(body, dict) else None


def _required_text(value, label, maximum):
    if not isinstance(value, str):
        raise ValueError(f'{label} is required.')
    normalized = ' '.join(value.split())
    if not normalized or len(normalized) > maximum:
        raise ValueError(f'{label} must be between 1 and {maximum} characters.')
    return normalized


def _instrument_fields(body):
    instrument_type = body.get('instrument_type')
    if not isinstance(instrument_type, str) or instrument_type not in INSTRUMENT_TYPES:
        raise ValueError('Instrument type must be stock, etf, or mutual_fund.')
    identifier = _required_text(body.get('identifier'), 'Identifier', 80).upper()
    if not IDENTIFIER_PATTERN.fullmatch(identifier):
        raise ValueError('Identifier contains unsupported characters.')
    name = _required_text(body.get('name'), 'Instrument name', 120)
    return instrument_type, identifier, name


def _portfolio_dict(portfolio):
    return {'id': portfolio.id, 'name': portfolio.name, 'created_at': portfolio.created_at.isoformat()}


def _holding_dict(holding):
    return {
        'id': holding.id,
        'portfolio_id': holding.portfolio_id,
        'instrument_type': holding.instrument_type,
        'identifier': holding.identifier,
        'name': holding.name,
        'quantity': format(holding.quantity, 'f'),
        'average_price': format(holding.average_price, 'f') if holding.average_price is not None else None,
        'acquisition_date': holding.acquisition_date.isoformat() if holding.acquisition_date else None,
        'notes': holding.notes,
    }


def _watchlist_dict(item):
    return {
        'id': item.id,
        'instrument_type': item.instrument_type,
        'identifier': item.identifier,
        'name': item.name,
        'created_at': item.created_at.isoformat(),
    }


def _start_authenticated_session(user):
    regenerate = getattr(current_app.session_interface, 'regenerate', None)
    if regenerate:
        regenerate(session)
    session.clear()
    session['user_id'] = user.id
    session['csrf_token'] = secrets.token_urlsafe(32)
    session.permanent = True


@account_api.get('/auth/csrf')
def csrf_token():
    token = session.get('csrf_token')
    if not token:
        token = secrets.token_urlsafe(32)
        session['csrf_token'] = token
    session.permanent = True
    return jsonify(csrf_token=token)


@account_api.get('/auth/me')
def current_account():
    user_id = session.get('user_id')
    if not user_id:
        return jsonify(user=None)
    user = db.session.get(User, user_id)
    if not user:
        session.clear()
        return jsonify(user=None)
    return jsonify(user={'id': user.id, 'username': user.username})


@account_api.post('/auth/register')
def register():
    body = _payload()
    if body is None:
        return _error('A JSON request body is required.', 400)
    try:
        username = _required_text(body.get('username'), 'Username', 40).lower()
        password = body.get('password')
        if not USERNAME_PATTERN.fullmatch(username):
            raise ValueError('Username must use 3-40 letters, numbers, or underscores.')
        if not isinstance(password, str) or not 12 <= len(password) <= 128:
            raise ValueError('Password must be between 12 and 128 characters.')
        mobile = body.get('mobile_number')
        if mobile is not None:
            mobile = ''.join(str(mobile).split())
            if not re.fullmatch(r'\+?[0-9]{7,15}', mobile):
                raise ValueError('Mobile number must be 7-15 digits, optionally prefixed by +.')
        user = User(
            username=username,
            mobile_number=mobile,
            password_hash=generate_password_hash(password),
        )
        db.session.add(user)
        db.session.commit()
    except ValueError as exc:
        db.session.rollback()
        return _error(str(exc), 400)
    except IntegrityError:
        db.session.rollback()
        return _error('That username or mobile number is already registered.', 409)

    _start_authenticated_session(user)
    return jsonify(user={'id': user.id, 'username': user.username}), 201


@account_api.post('/auth/login')
def login():
    body = _payload()
    if body is None:
        return _error('A JSON request body is required.', 400)
    username = body.get('username')
    password = body.get('password')
    if not isinstance(username, str) or not isinstance(password, str):
        return _error('Username or password is incorrect.', 401)
    user = User.query.filter_by(username=username.strip().lower()).first()
    if not user or not check_password_hash(user.password_hash, password):
        return _error('Username or password is incorrect.', 401)

    _start_authenticated_session(user)
    return jsonify(user={'id': user.id, 'username': user.username})


@account_api.post('/auth/logout')
@_require_authenticated
def logout():
    session.clear()
    return jsonify(ok=True)


@account_api.get('/account/portfolios')
@_require_authenticated
def list_portfolios():
    portfolios = Portfolio.query.filter_by(owner_id=session['user_id']).order_by(Portfolio.id).all()
    return jsonify(portfolios=[_portfolio_dict(portfolio) for portfolio in portfolios])


@account_api.post('/account/portfolios')
@_require_authenticated
def create_portfolio():
    body = _payload()
    if body is None:
        return _error('A JSON request body is required.', 400)
    try:
        name = _required_text(body.get('name'), 'Portfolio name', 80)
    except ValueError as exc:
        return _error(str(exc), 400)
    portfolio = Portfolio(owner_id=session['user_id'], name=name)
    db.session.add(portfolio)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return _error('A portfolio with that name already exists.', 409)
    return jsonify(portfolio=_portfolio_dict(portfolio)), 201


@account_api.patch('/account/portfolios/<int:portfolio_id>')
@_require_authenticated
def rename_portfolio(portfolio_id):
    portfolio = Portfolio.query.filter_by(id=portfolio_id, owner_id=session['user_id']).first()
    if not portfolio:
        return _error('Portfolio not found.', 404)
    body = _payload()
    if body is None:
        return _error('A JSON request body is required.', 400)
    try:
        portfolio.name = _required_text(body.get('name'), 'Portfolio name', 80)
        db.session.commit()
    except ValueError as exc:
        db.session.rollback()
        return _error(str(exc), 400)
    except IntegrityError:
        db.session.rollback()
        return _error('A portfolio with that name already exists.', 409)
    return jsonify(portfolio=_portfolio_dict(portfolio))


@account_api.delete('/account/portfolios/<int:portfolio_id>')
@_require_authenticated
def delete_portfolio(portfolio_id):
    portfolio = Portfolio.query.filter_by(id=portfolio_id, owner_id=session['user_id']).first()
    if not portfolio:
        return _error('Portfolio not found.', 404)
    db.session.delete(portfolio)
    db.session.commit()
    return jsonify(ok=True)


@account_api.get('/account/portfolios/<int:portfolio_id>/holdings')
@_require_authenticated
def list_holdings(portfolio_id):
    portfolio = Portfolio.query.filter_by(id=portfolio_id, owner_id=session['user_id']).first()
    if not portfolio:
        return _error('Portfolio not found.', 404)
    holdings = Holding.query.filter_by(portfolio_id=portfolio.id).order_by(Holding.id).all()
    return jsonify(holdings=[_holding_dict(holding) for holding in holdings])


@account_api.post('/account/portfolios/<int:portfolio_id>/holdings')
@_require_authenticated
def add_holding(portfolio_id):
    portfolio = Portfolio.query.filter_by(id=portfolio_id, owner_id=session['user_id']).first()
    if not portfolio:
        return _error('Portfolio not found.', 404)
    body = _payload()
    if body is None:
        return _error('A JSON request body is required.', 400)
    try:
        instrument_type, identifier, name = _instrument_fields(body)
        quantity = Decimal(str(body.get('quantity', '')))
        if (
            not quantity.is_finite()
            or quantity <= 0
            or quantity > Decimal('99999999999999')
            or quantity.as_tuple().exponent < -6
        ):
            raise ValueError('Quantity must be positive and finite, with at most 6 decimal places.')
        average_value = body.get('average_price')
        average_price = None if average_value in (None, '') else Decimal(str(average_value))
        if average_price is not None and (
            not average_price.is_finite()
            or average_price < 0
            or average_price > Decimal('99999999999999')
            or average_price.as_tuple().exponent < -6
        ):
            raise ValueError('Average price must be non-negative and finite, with at most 6 decimal places.')
        date_value = body.get('acquisition_date')
        acquisition_date = None if date_value in (None, '') else date.fromisoformat(date_value)
        notes = body.get('notes')
        if notes is not None and (not isinstance(notes, str) or len(notes) > 500):
            raise ValueError('Notes must be 500 characters or fewer.')
    except (ValueError, InvalidOperation, TypeError) as exc:
        return _error(str(exc) or 'Invalid holding details.', 400)

    holding = Holding(
        portfolio_id=portfolio.id,
        instrument_type=instrument_type,
        identifier=identifier,
        name=name,
        quantity=quantity,
        average_price=average_price,
        acquisition_date=acquisition_date,
        notes=notes.strip() if notes else None,
    )
    db.session.add(holding)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return _error('This instrument already exists in the portfolio; edit its existing holding instead.', 409)
    return jsonify(holding=_holding_dict(holding)), 201


@account_api.delete('/account/portfolios/<int:portfolio_id>/holdings/<int:holding_id>')
@_require_authenticated
def delete_holding(portfolio_id, holding_id):
    portfolio = Portfolio.query.filter_by(id=portfolio_id, owner_id=session['user_id']).first()
    if not portfolio:
        return _error('Portfolio not found.', 404)
    holding = Holding.query.filter_by(id=holding_id, portfolio_id=portfolio.id).first()
    if not holding:
        return _error('Holding not found.', 404)
    db.session.delete(holding)
    db.session.commit()
    return jsonify(ok=True)


@account_api.get('/account/watchlist')
@_require_authenticated
def list_watchlist():
    items = WatchlistItem.query.filter_by(owner_id=session['user_id']).order_by(WatchlistItem.id).all()
    return jsonify(items=[_watchlist_dict(item) for item in items])


@account_api.post('/account/watchlist')
@_require_authenticated
def add_watchlist_item():
    body = _payload()
    if body is None:
        return _error('A JSON request body is required.', 400)
    try:
        instrument_type, identifier, name = _instrument_fields(body)
    except ValueError as exc:
        return _error(str(exc), 400)
    item = WatchlistItem(
        owner_id=session['user_id'],
        instrument_type=instrument_type,
        identifier=identifier,
        name=name,
    )
    db.session.add(item)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return _error('This instrument is already in your watchlist.', 409)
    return jsonify(item=_watchlist_dict(item)), 201


@account_api.delete('/account/watchlist/<int:item_id>')
@_require_authenticated
def remove_watchlist_item(item_id):
    item = WatchlistItem.query.filter_by(id=item_id, owner_id=session['user_id']).first()
    if not item:
        return _error('Watchlist item not found.', 404)
    db.session.delete(item)
    db.session.commit()
    return jsonify(ok=True)
