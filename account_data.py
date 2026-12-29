import os
from datetime import datetime, timezone
from pathlib import Path

from flask import Flask
from flask_sqlalchemy import SQLAlchemy


db = SQLAlchemy()


class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(40), nullable=False, unique=True)
    mobile_number = db.Column(db.String(20), unique=True)
    password_hash = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class Portfolio(db.Model):
    __table_args__ = (
        db.UniqueConstraint('owner_id', 'name', name='uq_portfolio_owner_name'),
    )

    id = db.Column(db.Integer, primary_key=True)
    owner_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False, index=True)
    name = db.Column(db.String(80), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    holdings = db.relationship('Holding', cascade='all, delete-orphan', passive_deletes=True)


class Holding(db.Model):
    __table_args__ = (
        db.UniqueConstraint(
            'portfolio_id',
            'instrument_type',
            'identifier',
            name='uq_holding_instrument_per_portfolio',
        ),
        db.CheckConstraint('quantity > 0', name='ck_holding_quantity_positive'),
        db.CheckConstraint('average_price IS NULL OR average_price >= 0', name='ck_holding_price_nonnegative'),
        db.CheckConstraint(
            "instrument_type IN ('stock', 'etf', 'mutual_fund')",
            name='ck_holding_instrument_type',
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    portfolio_id = db.Column(db.Integer, db.ForeignKey('portfolio.id', ondelete='CASCADE'), nullable=False, index=True)
    instrument_type = db.Column(db.String(20), nullable=False)
    identifier = db.Column(db.String(80), nullable=False)
    name = db.Column(db.String(120), nullable=False)
    quantity = db.Column(db.Numeric(20, 6), nullable=False)
    average_price = db.Column(db.Numeric(20, 6))
    acquisition_date = db.Column(db.Date)
    notes = db.Column(db.String(500))


class WatchlistItem(db.Model):
    __table_args__ = (
        db.UniqueConstraint(
            'owner_id',
            'instrument_type',
            'identifier',
            name='uq_watchlist_instrument_per_owner',
        ),
        db.CheckConstraint(
            "instrument_type IN ('stock', 'etf', 'mutual_fund')",
            name='ck_watchlist_instrument_type',
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    owner_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False, index=True)
    instrument_type = db.Column(db.String(20), nullable=False)
    identifier = db.Column(db.String(80), nullable=False)
    name = db.Column(db.String(120), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


def _database_uri(app: Flask) -> tuple[str, bool]:
    configured_uri = os.environ.get('DATABASE_URL', '').strip()
    production = os.environ.get('STOCKSENSE_ENV', '').lower() == 'production'
    if configured_uri:
        if configured_uri.startswith('postgres://'):
            configured_uri = configured_uri.replace('postgres://', 'postgresql+psycopg://', 1)
        elif configured_uri.startswith('postgresql://'):
            configured_uri = configured_uri.replace('postgresql://', 'postgresql+psycopg://', 1)
        if production and not configured_uri.startswith('postgresql+psycopg://'):
            raise RuntimeError('Production account storage requires a PostgreSQL DATABASE_URL.')
        return configured_uri, True

    if production:
        return 'sqlite://', False

    instance_dir = Path(app.instance_path)
    instance_dir.mkdir(parents=True, exist_ok=True)
    return f'sqlite:///{instance_dir / "account_data.sqlite3"}', True


def init_account_storage(app: Flask, session_interface=None) -> None:
    database_uri, storage_ready = _database_uri(app)
    app.config.update(
        SQLALCHEMY_DATABASE_URI=database_uri,
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        SQLALCHEMY_ENGINE_OPTIONS=(
            {'connect_args': {'check_same_thread': False}}
            if database_uri.startswith('sqlite:')
            else {}
        ),
        ACCOUNT_STORAGE_READY=storage_ready,
        SESSION_TYPE='sqlalchemy',
        SESSION_SQLALCHEMY=db,
        SESSION_SQLALCHEMY_TABLE='server_sessions',
        SESSION_KEY_PREFIX='stocksense:',
        SESSION_PERMANENT=True,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SECURE=os.environ.get('STOCKSENSE_ENV', '').lower() == 'production',
        SESSION_COOKIE_SAMESITE='Lax',
        PERMANENT_SESSION_LIFETIME=12 * 60 * 60,
    )
    db.init_app(app)

    from sqlalchemy import event

    if session_interface is None:
        from flask_session import Session

        Session(app)
    else:
        app.session_interface = session_interface
    if storage_ready:
        with app.app_context():
            if database_uri.startswith('sqlite:'):
                def enable_sqlite_foreign_keys(connection, _record):
                    cursor = connection.cursor()
                    cursor.execute('PRAGMA foreign_keys=ON')
                    cursor.close()

                event.listen(db.engine, 'connect', enable_sqlite_foreign_keys)
            db.create_all()
