"""Analysis controller: ask a language model about your spending, with your own API key.

The user picks a provider and model and saves their key, which is stored encrypted and
shown only by its last four characters. Nothing leaves ExpenseFlow until the user
previews the exact payload and presses Send. Without a key, or when the provider fails,
the page shows a cached sample answer instead, never an error page.

The shared demo account behind "Try the demo" never stores or uses a key: every visitor
signs in to it, so a key saved there could be spent by anyone.
"""
import json

from flask import Blueprint, current_app, flash, g, redirect, render_template, request, url_for

from . import db, llm
from .analysis_data import DEFAULT_QUESTION, MAX_QUESTION, PRESET_QUESTIONS, build_payload, sample_answer
from .auth import login_required
from .seed import DEMO_EMAIL

bp = Blueprint("analysis", __name__, url_prefix="/analysis")

SAMPLE_LABEL = "Sample answer (cached, not from a model)"
NO_KEY = "No API key saved."
UNREADABLE_KEY = "Your saved key can no longer be read because the server secret changed. Enter it again."
DEMO_NO_KEY = (
    "The shared demo account cannot store an API key, because every visitor uses it. "
    "Register your own account to ask a model with your key."
)


def _is_demo():
    return g.user["email"] == DEMO_EMAIL


def _settings(user_id):
    """The saved settings for display, plus the usable plaintext key (never rendered)."""
    row = None if _is_demo() else db.get_llm_settings(user_id)
    if row is None:
        view = {"provider": "anthropic", "model": llm.DEFAULT_MODELS["anthropic"], "last4": None, "unreadable": False}
        return view, None
    key = llm.decrypt_key(current_app.config["SECRET_KEY"], row["key_encrypted"])
    view = {"provider": row["provider"], "model": row["model"], "last4": row["key_last4"], "unreadable": key is None}
    return view, key


def _question():
    question = " ".join(request.form.get("question", "").split())[:MAX_QUESTION]
    return question or DEFAULT_QUESTION


def _render(settings, question=DEFAULT_QUESTION, include_rows=False, **extra):
    return render_template(
        "analysis.html",
        settings=settings,
        providers=llm.PROVIDERS,
        suggestions=llm.MODEL_SUGGESTIONS,
        defaults=llm.DEFAULT_MODELS,
        presets=PRESET_QUESTIONS,
        question=question,
        include_rows=include_rows,
        system_prompt=llm.SYSTEM_PROMPT,
        unreadable_message=UNREADABLE_KEY,
        demo=_is_demo(),
        demo_message=DEMO_NO_KEY,
        **extra,
    )


@bp.route("/")
@login_required
def page():
    settings, _ = _settings(g.user["id"])
    return _render(settings)


@bp.route("/key", methods=["POST"])
@login_required
def save_key():
    user_id = g.user["id"]
    if _is_demo():
        flash(DEMO_NO_KEY, "danger")
        return redirect(url_for("analysis.page"))
    provider = request.form.get("provider", "")
    model = request.form.get("model", "").strip()
    api_key = request.form.get("api_key", "").strip()
    existing, existing_key = _settings(user_id)
    error = None
    if provider not in llm.PROVIDERS:
        error = "Choose Anthropic or OpenAI."
    elif not llm.MODEL_RE.match(model):
        error = "Enter a model name of up to 80 letters, digits, dots, dashes, colons or underscores."
    elif api_key and not llm.KEY_RE.match(api_key):
        error = "That does not look like an API key: it should be 8 to 400 characters with no spaces."
    elif not api_key and existing_key is None:
        error = UNREADABLE_KEY if existing["unreadable"] else "Enter your API key."
    elif not api_key and provider != existing["provider"]:
        # Keeping the old key would send one provider's secret to the other provider.
        error = (
            f"Enter your {llm.PROVIDERS[provider]} API key. The saved key is for "
            f"{llm.PROVIDERS[existing['provider']]} and is never sent to another provider."
        )
    if error:
        flash(error, "danger")
        return redirect(url_for("analysis.page"))
    if api_key:
        encrypted = llm.encrypt_key(current_app.config["SECRET_KEY"], api_key)
        db.save_llm_settings(user_id, provider, model, encrypted, api_key[-4:])
        last4 = api_key[-4:]
    else:
        db.save_llm_settings(user_id, provider, model)
        last4 = existing["last4"]
    flash(f"Saved. Key ending in {last4}.", "success")
    return redirect(url_for("analysis.page"))


@bp.route("/key/delete", methods=["POST"])
@login_required
def delete_key():
    db.delete_llm_settings(g.user["id"])
    flash("Key deleted.", "success")
    return redirect(url_for("analysis.page"))


@bp.route("/preview", methods=["POST"])
@login_required
def preview():
    settings, key = _settings(g.user["id"])
    question, include_rows = _question(), request.form.get("include_rows") == "1"
    payload = build_payload(g.user["id"], question, include_rows)
    return _render(
        settings,
        question,
        include_rows,
        payload_json=json.dumps(payload, indent=2),
        can_send=key is not None,
    )


@bp.route("/run", methods=["POST"])
@login_required
def run():
    settings, key = _settings(g.user["id"])
    question, include_rows = _question(), request.form.get("include_rows") == "1"
    payload = build_payload(g.user["id"], question, include_rows)
    if key is None:
        result, reason = None, UNREADABLE_KEY if settings["unreadable"] else NO_KEY
    else:
        result = llm.ask(settings["provider"], settings["model"], key, payload)
        reason = None if result["ok"] else f"The provider did not answer: {result['error']}"
    if result is not None and result["ok"]:
        answer = {
            "label": f"Answer from {llm.PROVIDERS[result['provider']]} · {result['model_used']}",
            "text": result["text"],
            "sample": False,
            "reason": None,
            "sent": True,
        }
    else:
        answer = {
            "label": SAMPLE_LABEL,
            "text": sample_answer(payload),
            "sample": True,
            "reason": reason,
            "sent": result is not None,
        }
    return _render(settings, question, include_rows, answer=answer, payload_json=json.dumps(payload, indent=2))
