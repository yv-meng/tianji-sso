# Tianji Insight Hub (tianji-sso)

TOS 7 Deb application (iframe / `.sock`): a TOS-authenticated gateway, access-audit portal and
webhook event bridge for Tianji.

## Integration points

- **TOS authentication**: platform `Cookie` + `X-Csrf-Token` headers required (HTTP 401 otherwise).
- **Upstream health probe**: `GET /api/health` probes the configured upstream Tianji
  `/health` endpoint (default `http://127.0.0.1:12345`).
- **Webhook bridge**: `POST /v2/proxy/tianji-sso/api/webhook` normalizes Tianji event payloads
  (`type`/`action` or `event` strings; `monitor`/`website`/`incident`/`statusPage`/`survey`/`user`/`workspace`/`notification`/`data` blocks):
  - monitors: `monitor-up`/`monitor-created`/`monitor-updated` (low), `monitor-deleted`/`monitor-event` (medium), `monitor-down` (high)
  - incidents: `incident-resolved` (low), `incident-updated`/`incident-deleted`/`incident-event` (medium), `incident-created` (high)
  - websites / status pages / surveys / pageviews: `*-created`/`*-updated`/`pageview`/`survey-response` (low), `*-deleted`/`*-event` (medium), `website-error` (high)
  - notifications / users / workspaces / auth: `notification-sent` (low), `notification-failed` (high), `user-*`, `workspace-*`, `login-failed` (high), `login-success` (low), `error`
- **Audit**: `GET /api/audit` records access and normalized webhook events (JSONL, 2 MB rotation).

## Build / test

```bash
python3 gateway-kit/generate.py --app=tianji-sso --name="Tianji Insight Hub" \
  --adapter=tianji --upstream=http://127.0.0.1:12345 \
  --repo=https://github.com/yv-meng/tianji-sso --version=1.0.0
python3 test_deb_local.py tianji-sso <work_dir>
```

## Runtime permissions

| Permission / path | Purpose |
|---|---|
| Unix socket `/var/api/tianji-sso.sock` | TOS platform proxy |
| `/usr/local/tianji-sso/data`, `logs` | config + audit logs |
| system user/group `tianji-sso` (created by postinst) | isolated runtime |
| Shared Folder: None | no shared folders used |
