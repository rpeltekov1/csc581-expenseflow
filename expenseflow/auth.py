"""Accounts: register, log in, log out, and the login_required guard.

Passwords are stored only as salted scrypt hashes (werkzeug). The session cookie holds
the user id, signed with SECRET_KEY; every transaction query is scoped to that id.
"""
import functools
import re

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from . import db

bp = Blueprint("auth", __name__)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MIN_PASSWORD = 8


@bp.before_app_request
def load_logged_in_user():
    user_id = session.get("user_id")
    g.user = db.get_user(user_id) if user_id is not None else None


def login_required(view):
    @functools.wraps(view)
    def wrapped(**kwargs):
        if g.user is None:
            return redirect(url_for("auth.login", next=request.path))
        return view(**kwargs)

    return wrapped


def _safe_next(target):
    """Only follow local paths after login, never an outside URL."""
    if target and target.startswith("/") and not target.startswith("//"):
        return target
    return url_for("transactions.index")


@bp.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        error = None
        if not EMAIL_RE.match(email) or len(email) > 254:
            error = "Enter a valid email address."
        elif len(password) < MIN_PASSWORD:
            error = f"Password must be at least {MIN_PASSWORD} characters."
        elif password != request.form.get("confirm", ""):
            error = "Passwords do not match."
        if error is None:
            try:
                user_id = db.create_user(email, generate_password_hash(password))
            except IntegrityError:
                error = "An account with that email already exists."
            else:
                session.clear()
                session["user_id"] = user_id
                return redirect(url_for("transactions.index"))
        flash(error, "danger")
    return render_template("auth.html", mode="register")


@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        user = db.get_user_by_email(email)
        if user is None or not check_password_hash(user["password_hash"], request.form.get("password", "")):
            flash("Incorrect email or password.", "danger")
        else:
            session.clear()
            session["user_id"] = user["id"]
            return redirect(_safe_next(request.args.get("next")))
    return render_template("auth.html", mode="login")


@bp.route("/demo", methods=["POST"])
def demo():
    """One click into the sample account, for presentations; DEMO_LOGIN=0 turns it off."""
    if not current_app.config["DEMO_LOGIN"]:
        abort(404)
    from .seed import DEMO_EMAIL, seed_demo

    user = db.get_user_by_email(DEMO_EMAIL)
    user_id = user["id"] if user is not None else seed_demo()
    session.clear()
    session["user_id"] = user_id
    return redirect(url_for("transactions.index"))


@bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("auth.login"))
