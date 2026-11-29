"""Generate strong SECRET_KEY / ENCRYPTION_KEY in .env — security hardening (C-2).

Run from the repository root, e.g.:
    python scripts/generate_secrets.py
or automatically from start_noc.sh / start_noc.bat.
Requires the cryptography package (present in backend/.venv).
"""

import os
import re
import secrets as _secrets

from cryptography.fernet import Fernet

_PLACEHOLDERS = {
    "",
    "change-me",
    "change-me-to-a-random-string-at-least-32-chars-long",
    "default_insecure_development_secret_key_min_32_chars_long",
    "jXL2rNMutTppQNsWCDBzDlrraJ0egugtRM81623S1Bc=",
    "change-me-generate-with-fernet",
}

ENV_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")


def _current_value(content: str, key: str) -> str | None:
    match = re.search(rf"^{key}=(.+)$", content, flags=re.MULTILINE)
    return match.group(1).strip().strip('"').strip("'") if match else None


def _is_weak(value: str | None) -> bool:
    # Explicit placeholder OR suspiciously short value
    return value is None or value in _PLACEHOLDERS or len(value) < 20


def _replace(content: str, key: str, value: str) -> str:
    new_line = f"{key}={value}"
    if re.search(rf"^{key}=.*$", content, flags=re.MULTILINE):
        return re.sub(rf"^{key}=.*$", new_line, content, flags=re.MULTILINE)
    return content.rstrip("\n") + "\n" + new_line + "\n"


def main() -> None:
    if not os.path.exists(ENV_PATH):
        print("[generate-secrets] .env not found — nothing to patch.")
        return

    with open(ENV_PATH, "r", encoding="utf-8") as handle:
        content = handle.read()

    changed = False

    if _is_weak(_current_value(content, "SECRET_KEY")):
        content = _replace(content, "SECRET_KEY", _secrets.token_urlsafe(48))
        changed = True
        print("[generate-secrets] Generated new SECRET_KEY.")

    if _is_weak(_current_value(content, "ENCRYPTION_KEY")):
        content = _replace(content, "ENCRYPTION_KEY", Fernet.generate_key().decode())
        changed = True
        print("[generate-secrets] Generated new ENCRYPTION_KEY.")

    if _is_weak(_current_value(content, "DB_PASSWORD")):
        content = _replace(content, "DB_PASSWORD", _secrets.token_urlsafe(24))
        changed = True
        print("[generate-secrets] Generated new strong DB_PASSWORD.")

    if _is_weak(_current_value(content, "REDIS_PASSWORD")):
        content = _replace(content, "REDIS_PASSWORD", _secrets.token_urlsafe(24))
        changed = True
        print("[generate-secrets] Generated new strong REDIS_PASSWORD.")

    if _is_weak(_current_value(content, "FLOWER_PASSWORD")):
        content = _replace(content, "FLOWER_PASSWORD", _secrets.token_urlsafe(24))
        changed = True
        print("[generate-secrets] Generated new strong FLOWER_PASSWORD.")

    if changed:
        with open(ENV_PATH, "w", encoding="utf-8") as handle:
            handle.write(content)
        print("[generate-secrets] .env updated with strong secrets.")
    else:
        print("[generate-secrets] Secrets already strong — no changes.")


if __name__ == "__main__":
    main()