"""ExpenseFlow application factory.

Layers: Flask blueprints (controllers) -> expenseflow.db (data access, SQLAlchemy Core)
-> SQLite locally or PostgreSQL in production; Jinja templates are the views.
"""
import os

from flask import Flask

from . import db
from .money import format_cents


def create_app(test_config=None):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("SECRET_KEY", "dev-only-change-me"),
        DATABASE_URL=os.environ.get("DATABASE_URL", ""),
    )
    if test_config:
        app.config.update(test_config)

    db.init_app(app)
    app.add_template_filter(format_cents, "money")

    from .transactions import bp as transactions_bp

    app.register_blueprint(transactions_bp)
    return app
