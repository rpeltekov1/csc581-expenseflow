"""ExpenseFlow application factory.

Layers: Flask blueprints (controllers) -> expenseflow.db (data access, SQLAlchemy Core)
-> SQLite locally or PostgreSQL in production; Jinja templates are the views.
"""
import os

from flask import Flask
from werkzeug.middleware.proxy_fix import ProxyFix
from flask_wtf.csrf import CSRFProtect

from . import db
from .money import format_cents, format_usd

csrf = CSRFProtect()


def create_app(test_config=None):
    app = Flask(__name__, instance_relative_config=True)
    # Render terminates HTTPS at its proxy; trust one hop of X-Forwarded-* headers.
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("SECRET_KEY", "dev-only-change-me"),
        DATABASE_URL=os.environ.get("DATABASE_URL", ""),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        # Render serves HTTPS, so production sets this to 1; plain-HTTP localhost cannot.
        SESSION_COOKIE_SECURE=os.environ.get("SESSION_COOKIE_SECURE") == "1",
        # The "Try the demo" button on the login page; DEMO_LOGIN=0 removes it.
        DEMO_LOGIN=os.environ.get("DEMO_LOGIN", "1") != "0",
        # Statement uploads: a year of card activity is well under this.
        MAX_CONTENT_LENGTH=2 * 1024 * 1024,
    )
    if test_config:
        app.config.update(test_config)

    db.init_app(app)
    csrf.init_app(app)
    app.add_template_filter(format_cents, "money")
    app.add_template_filter(format_usd, "usd")

    from .analysis import bp as analysis_bp
    from .auth import bp as auth_bp
    from .importer import bp as importer_bp
    from .reports import bp as reports_bp
    from .transactions import bp as transactions_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(transactions_bp)
    app.register_blueprint(reports_bp)
    app.register_blueprint(importer_bp)
    app.register_blueprint(analysis_bp)

    @app.get("/healthz")
    @csrf.exempt
    def healthz():
        """Render's health check: 200 only when the database answers."""
        with app.extensions["engine"].connect() as conn:
            conn.exec_driver_sql("SELECT 1")
        return {"status": "ok"}

    from .seed import register_commands

    register_commands(app)
    return app
