# urirun-connector-twilio-voice

Fail-closed URI Process connector for Twilio Programmable Voice. It plans an
outbound call by default and only creates/cancels a real call when both mutation
gates are enabled, the destination is allowlisted and a consent reference is
provided.

## Routes

- `twilio://host/voice/doctor/query/report`
- `twilio://host/call/command/create`
- `twilio://host/call/query/status`
- `twilio://host/call/command/cancel`

`call/command/create` accepts an E.164 `to`, a plain `message`, optional
`language` and `apply=false`. The connector generates bounded TwiML itself; it
does not accept executable TwiML or an arbitrary instruction URL.

## Configuration

Credentials may be provided directly or with a `_FILE` suffix:

```text
TWILIO_ACCOUNT_SID
TWILIO_API_KEY_SID
TWILIO_API_KEY_SECRET
TWILIO_VOICE_FROM
TWILIO_VOICE_ALLOWED_TO=+48123456789
AUTONOMY_MUTATIONS_ENABLED=0
TWILIO_VOICE_APPLY=0
```

Production requirements:

1. record a lawful contact/consent basis outside the connector;
2. pass its opaque id as `consent_reference`;
3. allowlist the exact destination;
4. enable both mutation gates for the execution window;
5. monitor `call/query/status` and stop/retry through OQL policy.

The connector never returns credentials. Inbound status webhooks belong in a
separate public callback service that validates `X-Twilio-Signature`.

## Test

```bash
python -m pytest -q
```

## Status

The connector and mocked lifecycle tests are complete. A live call remains
blocked until a Twilio account/number, credentials, destination allowlist,
consent policy and signed webhook endpoint are provisioned.
