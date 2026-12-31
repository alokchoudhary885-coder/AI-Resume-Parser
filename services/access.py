"""Server-side Google identity checks and per-session usage budgets."""
import os
import time
from contextvars import ContextVar
from pathlib import Path
from urllib.parse import urlsplit

import streamlit as st
from dotenv import load_dotenv
from streamlit.errors import StreamlitSecretNotFoundError

ENV_FILE = Path(__file__).resolve().parents[1] / ".env"
GOOGLE_METADATA = "https://accounts.google.com/.well-known/openid-configuration"
DEFAULTS = {"MAX_BATCH_FILES": 10, "MAX_FILE_MB": 5, "MAX_JD_CHARS": 30000,
            "REQUESTS_PER_MINUTE": 20, "ANALYSES_PER_SESSION": 10}
_local = ContextVar("local_operator", default=False)


class AccessDenied(PermissionError):
    """Safe message for a rejected action."""


class LimitReached(ValueError):
    """A local usage limit was reached before making a request."""


def is_local():
    return _local.get() and not st.runtime.exists()


def run_cli(main):
    """Permit existing local operator scripts only outside the web runtime."""
    if st.runtime.exists():
        raise AccessDenied("Local scripts cannot run in the dashboard.")
    token = _local.set(True)
    try:
        return main()
    finally:
        _local.reset(token)


def secret(name):
    try:
        return st.secrets.get(name)
    except StreamlitSecretNotFoundError:
        return None


def setting(name, default=""):
    value = secret(name)
    if value is None:
        load_dotenv(ENV_FILE, override=False, interpolate=False)
        value = os.getenv(name, default)
    return str(value).strip()


def limit(name):
    try:
        value = int(setting(name, DEFAULTS[name]))
    except ValueError:
        value = DEFAULTS[name]
    if name == "MAX_FILE_MB":
        value = min(value, 5)
    return max(1, value)


def production():
    # A hosted OAuth callback also fails closed if the operator omitted APP_ENV.
    auth = secret("auth") or {}
    return (setting("APP_ENV", "local").lower() != "local"
            or str(auth.get("redirect_uri", "")).lower().startswith("https://"))


def google_ready():
    auth = secret("auth") or {}
    try:
        callback = urlsplit(str(auth.get("redirect_uri", "")))
    except ValueError:
        return False
    local = callback.hostname in ("localhost", "127.0.0.1") and callback.scheme == "http"
    return bool(callback.hostname and not callback.username and not callback.password
                and (callback.scheme == "https" or (local and not production()))
                and not callback.query and not callback.fragment
                and auth.get("server_metadata_url") == GOOGLE_METADATA
                and auth.get("client_id") and auth.get("client_secret")
                and len(str(auth.get("cookie_secret", ""))) >= 32
                and callback.path.endswith("/oauth2callback"))


def identity():
    """Return only a verified, approved Google subject. Never trust widget state."""
    user = st.user
    if not google_ready() or user.get("is_logged_in") is not True:
        return None
    if user.get("iss") not in ("accounts.google.com", "https://accounts.google.com"):
        return None
    if (user.get("email_verified") is not True or not isinstance(user.get("sub"), str)
            or not user["sub"].strip()):
        return None
    expiry = user.get("exp")
    if not isinstance(expiry, (float, int)) or not expiry > time.time():
        return None
    approved = {item.strip().casefold() for item in setting("HR_EMAILS").split(",") if item.strip()}
    email = str(user.get("email") or "").strip().casefold()
    return user["sub"] if email and email in approved else None


def require_hr():
    if is_local():
        return
    subject = identity()
    if not subject or st.session_state.get("_owner") != subject:
        raise AccessDenied("Sign in with an approved HR account.")
    return subject


def check_batch(count, description=None):
    require_hr()
    if count > limit("MAX_BATCH_FILES"):
        raise LimitReached("Too many files. Reduce the batch size.")
    if description is not None and len(description) > limit("MAX_JD_CHARS"):
        raise LimitReached("The job description exceeds the configured limit.")


def check_size(data):
    if len(data) > limit("MAX_FILE_MB") * 1024 * 1024:
        raise LimitReached("File exceeds the configured upload limit.")


def charge(analysis=False):
    """Count attempts before work. Never sleep or retry inside a UI rerun."""
    require_hr()
    if is_local():
        return
    usage = st.session_state.setdefault("_usage", {"analyses": 0, "requests": []})
    if analysis:
        if usage["analyses"] >= limit("ANALYSES_PER_SESSION"):
            raise LimitReached("Analysis limit reached for this session.")
        usage["analyses"] += 1
    else:
        now = time.monotonic()
        recent = [t for t in usage["requests"] if now - t < 60]
        if len(recent) >= limit("REQUESTS_PER_MINUTE"):
            raise LimitReached(f"Request limit reached. Retry after {int(60 - now + recent[0]) + 1} seconds.")
        usage["requests"] = recent + [now]
