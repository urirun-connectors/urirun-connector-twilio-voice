from __future__ import annotations

import base64
import html
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

import urirun

from . import _urirun_compat

CONNECTOR_ID = "twilio-voice"
VOICE = _urirun_compat.connector(CONNECTOR_ID, scheme="twilio")
E164 = re.compile(r"^\+[1-9][0-9]{7,14}$")
CALL_SID = re.compile(r"^CA[0-9a-fA-F]{32}$")
LANGUAGE = re.compile(r"^[a-z]{2,3}(?:-[A-Z]{2})?$")


def _secret(name: str) -> str:
    file_name = os.getenv(f"{name}_FILE", "").strip()
    if file_name:
        return Path(file_name).read_text(encoding="utf-8").strip()
    return os.getenv(name, "").strip()


def _credentials() -> tuple[str, str, str]:
    account = _secret("TWILIO_ACCOUNT_SID")
    username = _secret("TWILIO_API_KEY_SID") or account
    password = _secret("TWILIO_API_KEY_SECRET") or _secret("TWILIO_AUTH_TOKEN")
    if not re.fullmatch(r"AC[0-9a-fA-F]{32}", account):
        raise RuntimeError("twilio_account_sid_missing")
    if not username or not password:
        raise RuntimeError("twilio_credentials_missing")
    return account, username, password


def _request(method: str, path: str, fields: dict[str, Any] | None = None) -> dict[str, Any]:
    account, username, password = _credentials()
    url = f"https://api.twilio.com/2010-04-01/Accounts/{account}/{path.lstrip('/')}"
    data = urllib.parse.urlencode(fields or {}).encode() if fields is not None else None
    auth = base64.b64encode(f"{username}:{password}".encode()).decode()
    request = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": f"Basic {auth}",
        "Accept": "application/json",
        "Content-Type": "application/x-www-form-urlencoded",
        "User-Agent": "urirun-connector-twilio-voice/0.1.0",
    })
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return json.loads(response.read().decode())
    except urllib.error.HTTPError as error:
        try:
            body = json.loads(error.read().decode())
            code = body.get("code")
        except Exception:
            code = None
        raise RuntimeError(f"twilio_http_{error.code}" + (f"_code_{code}" if code else "")) from error
    finally:
        username = password = ""


def _allowed_destination(to: str) -> bool:
    allowed = {item.strip() for item in os.getenv("TWILIO_VOICE_ALLOWED_TO", "").split(",") if item.strip()}
    return to in allowed


def _mutations_enabled() -> bool:
    return os.getenv("AUTONOMY_MUTATIONS_ENABLED") == "1" and os.getenv("TWILIO_VOICE_APPLY") == "1"


def _safe_call(call: dict[str, Any]) -> dict[str, Any]:
    return {key: call.get(key) for key in ("sid", "status", "direction", "date_created", "date_updated", "queue_time") if call.get(key) is not None}


@VOICE.handler("voice/doctor/query/report", isolated=True, meta={"label": "Twilio Voice readiness"})
def doctor() -> dict[str, Any]:
    account = _secret("TWILIO_ACCOUNT_SID")
    credentials = bool(account and (_secret("TWILIO_API_KEY_SECRET") or _secret("TWILIO_AUTH_TOKEN")))
    return urirun.ok(
        connector=CONNECTOR_ID,
        credentials_configured=credentials,
        from_configured=bool(_secret("TWILIO_VOICE_FROM")),
        allowed_destinations=len([item for item in os.getenv("TWILIO_VOICE_ALLOWED_TO", "").split(",") if item.strip()]),
        mutations_enabled=_mutations_enabled(),
        webhook_signature_validation_required=True,
        live_ready=credentials and bool(_secret("TWILIO_VOICE_FROM")) and _mutations_enabled(),
    )


@VOICE.handler("call/command/create", isolated=True, meta={"label": "Plan or create an outbound call"})
def call_create(to: str = "", message: str = "", language: str = "pl-PL", consent_reference: str = "", apply: bool = False) -> dict[str, Any]:
    destination = to.strip()
    if not E164.fullmatch(destination):
        return urirun.fail("twilio_destination_invalid")
    if not _allowed_destination(destination):
        return urirun.fail("twilio_destination_not_allowed")
    if not consent_reference.strip():
        return urirun.fail("twilio_consent_reference_required")
    if not message.strip() or len(message) > 2000:
        return urirun.fail("twilio_message_invalid")
    if not LANGUAGE.fullmatch(language):
        return urirun.fail("twilio_language_invalid")
    if not apply:
        return urirun.ok(connector=CONNECTOR_ID, dry_run=True, to=destination, language=language, consent_reference=consent_reference, message_chars=len(message))
    if not _mutations_enabled():
        return urirun.fail("twilio_voice_mutations_disabled")
    from_number = _secret("TWILIO_VOICE_FROM")
    if not E164.fullmatch(from_number):
        return urirun.fail("twilio_from_missing")
    twiml = f'<Response><Say language="{language}">{html.escape(message.strip())}</Say></Response>'
    try:
        call = _request("POST", "Calls.json", {"To": destination, "From": from_number, "Twiml": twiml})
        return urirun.ok(connector=CONNECTOR_ID, dry_run=False, consent_reference=consent_reference, call=_safe_call(call))
    except RuntimeError as error:
        return urirun.fail(str(error))


@VOICE.handler("call/query/status", isolated=True, meta={"label": "Query call status"})
def call_status(call_sid: str = "") -> dict[str, Any]:
    if not CALL_SID.fullmatch(call_sid.strip()):
        return urirun.fail("twilio_call_sid_invalid")
    try:
        call = _request("GET", f"Calls/{call_sid}.json")
        return urirun.ok(connector=CONNECTOR_ID, call=_safe_call(call))
    except RuntimeError as error:
        return urirun.fail(str(error))


@VOICE.handler("call/command/cancel", isolated=True, meta={"label": "Cancel a queued or active call"})
def call_cancel(call_sid: str = "", consent_reference: str = "", apply: bool = False) -> dict[str, Any]:
    if not CALL_SID.fullmatch(call_sid.strip()):
        return urirun.fail("twilio_call_sid_invalid")
    if not consent_reference.strip():
        return urirun.fail("twilio_consent_reference_required")
    if not apply:
        return urirun.ok(connector=CONNECTOR_ID, dry_run=True, call_sid=call_sid, action="cancel")
    if not _mutations_enabled():
        return urirun.fail("twilio_voice_mutations_disabled")
    try:
        call = _request("POST", f"Calls/{call_sid}.json", {"Status": "completed"})
        return urirun.ok(connector=CONNECTOR_ID, dry_run=False, consent_reference=consent_reference, call=_safe_call(call))
    except RuntimeError as error:
        return urirun.fail(str(error))


def urirun_bindings() -> dict[str, Any]:
    return VOICE.bindings()


def connector_manifest() -> dict[str, Any]:
    return VOICE.manifest(_urirun_compat.load_manifest(__package__))


def main(argv: list[str] | None = None) -> int:
    return VOICE.cli(argv, manifest_prose=_urirun_compat.load_manifest(__package__))


if __name__ == "__main__":
    import sys
    raise SystemExit(main())
