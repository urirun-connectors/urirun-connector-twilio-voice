from __future__ import annotations

from urirun_connector_twilio_voice import core


TO = "+48123456789"
SID = "CA" + "a" * 32


def configure(monkeypatch):
    monkeypatch.setenv("TWILIO_VOICE_ALLOWED_TO", TO)


def test_dry_run_requires_allowlist_and_consent(monkeypatch):
    configure(monkeypatch)
    assert core.call_create(to=TO, message="Dzień dobry", consent_reference="contact:founder")["ok"]
    assert core.call_create(to="+48999999999", message="test", consent_reference="contact:x")["error"] == "twilio_destination_not_allowed"
    assert core.call_create(to=TO, message="test")["error"] == "twilio_consent_reference_required"


def test_apply_fails_closed_without_dual_gate(monkeypatch):
    configure(monkeypatch)
    monkeypatch.setenv("TWILIO_VOICE_FROM", "+48111111111")
    assert core.call_create(to=TO, message="test", consent_reference="contact:founder", apply=True)["error"] == "twilio_voice_mutations_disabled"


def test_apply_and_status_return_only_safe_call_fields(monkeypatch):
    configure(monkeypatch)
    monkeypatch.setenv("AUTONOMY_MUTATIONS_ENABLED", "1")
    monkeypatch.setenv("TWILIO_VOICE_APPLY", "1")
    monkeypatch.setenv("TWILIO_VOICE_FROM", "+48111111111")
    monkeypatch.setattr(core, "_request", lambda method, path, fields=None: {
        "sid": SID, "status": "queued", "to": TO, "from": "+48111111111", "secret": "never-return"
    })
    created = core.call_create(to=TO, message="<test>", consent_reference="contact:founder", apply=True)
    assert created["ok"] and created["call"] == {"sid": SID, "status": "queued"}
    status = core.call_status(SID)
    assert status["ok"] and "secret" not in status["call"] and "to" not in status["call"]


def test_cancel_is_dry_run_first(monkeypatch):
    result = core.call_cancel(SID, consent_reference="contact:founder")
    assert result["ok"] and result["dry_run"] and result["action"] == "cancel"


def test_manifest_has_unique_declared_routes():
    manifest = core.connector_manifest()
    assert manifest["id"] == "twilio-voice"
    assert len(manifest["routes"]) == len(set(manifest["routes"])) == 4
