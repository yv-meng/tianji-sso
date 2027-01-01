"""Tianji 适配器：/health 健康检查 + 监控/网站/事件/状态页/问卷/用户/登录/通知 webhook 事件归一化。"""

import re

name = "tianji"


def health_url(upstream: str) -> str:
    base = str(upstream or "").rstrip("/")
    return f"{base}/health" if base else ""


def _text(value, limit: int = 240) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def _slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", str(text or "").lower()).strip("-")
    return s or "event"


def _classify(category: str, action: str, raw: str) -> tuple[str, str]:
    low = f"{category} {action} {raw}".lower()
    if "login" in low or "auth" in low or "signin" in low:
        if any(w in low for w in ("fail", "invalid", "denied", "lock", "error")):
            return "login-failed", "high"
        return "login-success", "low"
    if "monitor" in low or "uptime" in low or "heartbeat" in low:
        if any(w in low for w in ("down", "offline", "fail", "error", "timeout", "unreachable")):
            return "monitor-down", "high"
        if any(w in low for w in ("up", "online", "recover", "ok", "healthy")):
            return "monitor-up", "low"
        if any(w in low for w in ("delete", "remove")):
            return "monitor-deleted", "medium"
        if any(w in low for w in ("create", "add", "new")):
            return "monitor-created", "low"
        if any(w in low for w in ("update", "edit", "change")):
            return "monitor-updated", "low"
        return "monitor-event", "medium"
    if "incident" in low:
        if any(w in low for w in ("resolve", "close", "finish", "recover")):
            return "incident-resolved", "low"
        if any(w in low for w in ("delete", "remove")):
            return "incident-deleted", "medium"
        if any(w in low for w in ("create", "open", "new", "start")):
            return "incident-created", "high"
        if any(w in low for w in ("update", "edit", "change")):
            return "incident-updated", "medium"
        return "incident-event", "medium"
    if "statuspage" in low or "status-page" in low or "status_page" in low or "status page" in low or (category.lower() == "status" or "status_page" in low):
        if any(w in low for w in ("delete", "remove")):
            return "statuspage-deleted", "medium"
        if any(w in low for w in ("create", "add", "new")):
            return "statuspage-created", "low"
        if any(w in low for w in ("update", "edit", "change", "publish")):
            return "statuspage-updated", "low"
        return "statuspage-event", "medium"
    if "pageview" in low or "page_view" in low:
        return "pageview", "low"
    if "website" in low or "analytics" in low:
        if any(w in low for w in ("fail", "error")):
            return "website-error", "high"
        if any(w in low for w in ("delete", "remove")):
            return "website-deleted", "medium"
        if any(w in low for w in ("create", "add", "new")):
            return "website-created", "low"
        if any(w in low for w in ("update", "edit", "change")):
            return "website-updated", "low"
        return "website-event", "medium"
    if "survey" in low or "form" in low:
        if any(w in low for w in ("response", "submit", "answer")):
            return "survey-response", "low"
        if any(w in low for w in ("delete", "remove")):
            return "survey-deleted", "medium"
        if any(w in low for w in ("create", "add", "new")):
            return "survey-created", "low"
        if any(w in low for w in ("update", "edit", "change")):
            return "survey-updated", "low"
        return "survey-event", "medium"
    if "notification" in low or "sender" in low or "alert" in low:
        if any(w in low for w in ("fail", "error")):
            return "notification-failed", "high"
        if any(w in low for w in ("send", "sent", "trigger", "fire")):
            return "notification-sent", "low"
        return "notification-event", "medium"
    if "user" in low or "member" in low or "account" in low:
        if any(w in low for w in ("delete", "remove", "disable", "ban")):
            return "user-deleted", "high"
        if any(w in low for w in ("create", "add", "new", "invite")):
            return "user-created", "medium"
        return "user-updated", "medium"
    if "workspace" in low or "team" in low:
        if any(w in low for w in ("delete", "remove")):
            return "workspace-deleted", "medium"
        if any(w in low for w in ("create", "add", "new")):
            return "workspace-created", "low"
        return "workspace-updated", "low"
    if "fail" in low or "error" in low:
        return "error", "high"
    return (_slug(raw or f"{category}-{action}"), "medium")


def _dict(payload: dict, *keys):
    for key in keys:
        val = payload.get(key)
        if isinstance(val, dict):
            return val
    return {}


def parse_event(payload: dict) -> dict:
    if not isinstance(payload, dict):
        return {"source": "tianji", "event": "unknown", "severity": "medium",
                "title": str(payload)[:120], "body": "", "project": "", "actor": "", "url": ""}

    category = _text(payload.get("type") or payload.get("category") or payload.get("resource") or "", 60)
    action = _text(payload.get("action") or payload.get("operation") or payload.get("verb") or "", 60)
    raw_single = ""
    for key in ("event", "eventName", "eventType", "name"):
        val = payload.get(key)
        if isinstance(val, str) and val.strip():
            raw_single = val.strip()
            break
    raw = ".".join(x for x in (category, action) if x) if (category and action) else (raw_single or category or action or "unknown")
    if not category and raw_single:
        parts = re.split(r"[._:\s/\-]+", raw_single)
        category = parts[0] if parts else ""
        action = parts[1] if len(parts) > 1 else ""

    data = _dict(payload, "data", "payload") or {}
    obj = {}
    for key in ("monitor", "website", "incident", "statusPage", "status_page", "survey", "form",
                "user", "member", "workspace", "team", "notification", "sender"):
        v = payload.get(key)
        if isinstance(v, dict):
            obj = v
            break
        v2 = data.get(key)
        if isinstance(v2, dict):
            obj = v2
            break
    user_obj = payload.get("user") if isinstance(payload.get("user"), dict) else (data.get("user") if isinstance(data.get("user"), dict) else {})
    if not data:
        data = payload

    obj_name = _text(obj.get("name") or obj.get("title") or payload.get("name") or payload.get("title") or "", 140)
    obj_url = _text(obj.get("url") or payload.get("url") or data.get("url") or "", 200)
    actor_raw = payload.get("actor") or payload.get("username")
    if not actor_raw and isinstance(payload.get("user"), str):
        actor_raw = payload.get("user")
    if not actor_raw and isinstance(data.get("user"), str):
        actor_raw = data.get("user")
    actor = _text(actor_raw or data.get("username") or "", 80)
    if not actor and user_obj:
        actor = _text(user_obj.get("name") or user_obj.get("username") or user_obj.get("email") or "", 80)
    ident = _text(obj.get("id") or payload.get("id") or data.get("id") or "", 60)
    error_txt = _text(payload.get("error") or payload.get("message") or data.get("error") or "", 140)

    event, severity = _classify(category, action, raw)
    family, _, verb = event.partition("-")
    if family == "user":
        title_label = actor or obj_name or ident
    elif family in ("monitor", "website", "incident", "statuspage", "survey", "workspace", "notification"):
        title_label = obj_name or obj_url or ident or actor
    elif family == "pageview":
        title_label = obj_name or obj_url or ident or actor
    else:
        title_label = obj_name or obj_url or actor or ident or "item"

    if family in ("monitor", "website", "incident", "statuspage", "survey", "user", "workspace", "notification"):
        title_out = f"Tianji {family} {verb}: {title_label}"
    elif family == "pageview":
        title_out = f"Tianji pageview: {title_label}"
    elif event == "login-failed":
        title_out = f"Tianji login failed: {actor or 'unknown user'}"
    elif event == "login-success":
        title_out = f"Tianji login: {actor or 'unknown user'}"
    else:
        title_out = f"Tianji {verb}: {title_label}"

    if family in ("monitor", "website", "incident", "statuspage", "survey", "workspace", "notification"):
        project = obj_name or obj_url or title_label
    elif family == "user":
        project = title_label
    elif event in ("login-failed", "login-success"):
        project = actor or "Tianji auth"
    else:
        project = obj_name or obj_url or actor or title_label

    bits = []
    if raw:
        bits.append(f"event={raw}")
    if obj_url:
        bits.append(f"url={obj_url}")
    if ident:
        bits.append(f"id={ident}")
    if actor:
        bits.append(f"user={actor}")
    if error_txt:
        bits.append(f"error={error_txt}")
    body = _text(" | ".join(bits), 220)

    return {
        "source": "tianji",
        "event": event,
        "severity": severity,
        "title": title_out[:160],
        "body": body,
        "project": _text(project, 120),
        "actor": actor,
        "url": obj_url,
    }
