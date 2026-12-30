"""Configure local HireLens Google login without sending credentials anywhere."""
import csv
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import tempfile
import tkinter as tk
from tkinter import filedialog, simpledialog

import tomlkit
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parent
CALLBACK = "http://localhost:8501/oauth2callback"
METADATA = "https://accounts.google.com/.well-known/openid-configuration"


class SetupError(Exception):
    """Only fixed, public instructions may be shown to the operator."""


def google_client(source):
    payload = json.loads(source.read_text(encoding="utf-8-sig"))
    web = payload.get("web") if isinstance(payload, dict) else None
    if not isinstance(web, dict):
        raise SetupError("Select a Google OAuth Web application JSON file.")
    client, key = web.get("client_id"), web.get("client_secret")
    if not (isinstance(client, str) and re.fullmatch(r"[\w-]+\.apps\.googleusercontent\.com", client)
            and isinstance(key, str) and key.isprintable() and key.strip() == key and key):
        raise SetupError("Invalid Google web client. Download the credentials again.")
    redirects = web.get("redirect_uris")
    if redirects is not None and (not isinstance(redirects, list) or CALLBACK not in redirects):
        raise SetupError(f"Register {CALLBACK} in Google Cloud and download a fresh JSON file.")
    return client, key


def private_write(target, content):
    # Restrict the empty file before writing, then replace in the same directory.
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent, prefix=".secrets-", delete=False) as file:
        temporary = Path(file.name)
    try:
        if os.name == "nt":
            info = subprocess.check_output(["whoami", "/user", "/fo", "csv", "/nh"],
                                           stderr=subprocess.DEVNULL)
            sid = next(csv.reader(info.decode("ascii", errors="replace").splitlines()))[-1]
            subprocess.run(["icacls", str(temporary), "/inheritance:r", "/grant:r", f"*{sid}:F"],
                           check=True, capture_output=True)
        temporary.write_text(content, encoding="utf-8", newline="")
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)


def configure(source, ask_email, root=ROOT):
    target = root / ".streamlit" / "secrets.toml"
    if source.resolve().is_relative_to(root.resolve()):
        raise SetupError("Keep the Google JSON outside the project and select it again.")
    client, key = google_client(source)
    doc = tomlkit.parse(target.read_text(encoding="utf-8-sig") if target.exists() else "")
    approved = doc.get("HR_EMAILS")
    if approved is None:
        approved = os.getenv("HR_EMAILS")
        if approved is None:
            approved = dotenv_values(root / ".env", interpolate=False).get("HR_EMAILS")
    if not (approved or "").strip():
        email = ask_email()
        if email is None:
            return False
        if not re.fullmatch(r"[^\s,@]+@[^\s,@]+\.[^\s,@]+", email.strip()):
            raise SetupError("Enter one approved Google email address.")
        doc["HR_EMAILS"] = email.strip()
    if "auth" not in doc:
        doc["auth"] = tomlkit.table()
    auth = doc["auth"]
    if not isinstance(auth, dict):
        raise SetupError("Check the [auth] table in .streamlit/secrets.toml.")
    auth.update(redirect_uri=CALLBACK, server_metadata_url=METADATA,
                client_id=client, client_secret=key, cookie_secret=secrets.token_urlsafe(48))
    private_write(target, tomlkit.dumps(doc))
    return True


def setup():
    window = tk.Tk()
    window.withdraw()
    try:
        selected = filedialog.askopenfilename(parent=window, title="Select Google Web OAuth JSON",
                                              filetypes=[("Google OAuth JSON", "*.json")])
        if not selected:
            return False
        return configure(Path(selected), lambda: simpledialog.askstring(
            "HireLens AI", "Approved Google email for HR access", parent=window))
    finally:
        window.destroy()


def main():
    try:
        if not setup():
            print("Setup cancelled.")
            return 1
    except SetupError as error:
        print(error)
        return 1
    except Exception:
        # Parser and OS exceptions can include credentials or private paths.
        print("Setup failed. Check the JSON, existing secrets.toml and local file permissions.")
        return 1
    print("Google login configured. Open http://localhost:8501 after starting HireLens.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
