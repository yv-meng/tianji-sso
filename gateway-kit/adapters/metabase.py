"""Metabase 适配器：/api/health 健康检查 + 仪表盘/问题/集合/数据库/告警/订阅/用户/登录 webhook 事件归一化。"""

import re

name = "metabase"


def health_url(upstream: str) -> str:
    base = str(upstream or "").rstrip("/")
    return f"{base}/api/health" if base else ""


def _text(value, limit: int = 240) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def _slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", str(text or "").lower()).strip("-")
    return s or "event"


def _classify(category: str, action: str, raw: str) -> tuple[str, str]:
    low = f"{category} {action} {raw}".lower()
    if "login" in low or "auth" in low or "signin" in low or "session" in low:
        if any(w in low for w in ("fail", "invalid", "denied", "lock", "error")):
            return "login-failed", "high"
        return "login-success", "low"
    if "dashboard" in low:
        if any(w in low for w in ("fail", "error")):
            return "dashboard-error", "high"
        if any(w in low for w in ("delete", "remove")):
            return "dashboard-deleted", "medium"
        if any(w in low for w in ("create", "add", "new")):
            return "dashboard-created", "low"
        if any(w in low for w in ("update", "edit", "change", "subscribe")):
            return "dashboard-updated", "low"
        return "dashboard-event", "medium"
    if "question" in low or "card" in low:
        if any(w in low for w in ("fail", "error")):
            return "question-error", "high"
        if any(w in low for w in ("delete", "remove", "archive")):
            return "question-deleted", "medium"
        if any(w in low for w in ("create", "add", "new")):
            return "question-created", "low"
        if any(w in low for w in ("update", "edit", "change")):
            return "question-updated", "low"
        return "question-event", "medium"
    if "collection" in low:
        if any(w in low for w in ("delete", "remove")):
            return "collection-deleted", "medium"
        if any(w in low for w in ("create", "add", "new")):
            return "collection-created", "low"
        if any(w in low for w in ("update", "edit", "change")):
            return "collection-updated", "low"
        return "collection-event", "medium"
    if "database" in low or "datasource" in low or re.search(r"\bdb\b", low):
        if any(w in low for w in ("fail", "error")):
            return "database-error", "high"
        if any(w in low for w in ("delete", "remove")):
            return "database-deleted", "medium"
        if any(w in low for w in ("create", "add", "new")):
            return "database-created", "low"
        if any(w in low for w in ("update", "edit", "change", "sync", "connection")):
            return "database-updated", "low"
        return "database-event", "medium"
    if "alert" in low:
        if any(w in low for w in ("fail", "error")):
            return "alert-failed", "high"
        if any(w in low for w in ("delete", "remove")):
            return "alert-deleted", "medium"
        if any(w in low for w in ("create", "add", "new")):
            return "alert-created", "low"
        if any(w in low for w in ("update", "edit", "change")):
            return "alert-updated", "low"
        return "alert-event", "medium"
    if "pulse" in low or "subscription" in low:
        if any(w in low for w in ("fail", "error")):
            return "subscription-failed", "high"
        if any(w in low for w in ("delete", "remove")):
            return "subscription-deleted", "medium"
        if any(w in low for w in ("create", "add", "new")):
            return "subscription-created", "low"
        if any(w in low for w in ("update", "edit", "change")):
            return "subscription-updated", "low"
        return "subscription-event", "medium"
    if "group" in low or "permission" in low:
        if any(w in low for w in ("delete", "remove")):
            return "group-deleted", "medium"
        if any(w in low for w in ("create", "add", "new")):
            return "group-created", "low"
        return "group-updated", "low"
    if "user" in low or "account" in low:
        if any(w in low for w in ("delete", "remove", "disable")):
            return "user-deleted", "high"
        if any(w in low for w in ("create", "add", "new")):
            return "user-created", "medium"
        return "user-updated", "medium"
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
        return {"source": "metabase", "event": "unknown", "severity": "medium",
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
    for key in ("dashboard", "card", "question", "collection", "database", "alert", "pulse",
                "subscription", "user", "group", "timeline", "segment", "metric"):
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
    collection = payload.get("collection") if isinstance(payload.get("collection"), str) else ""
    coll_name = _text(collection or payload.get("collection_name") or "", 120)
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
    elif family in ("dashboard", "question", "collection", "database", "alert", "subscription"):
        title_label = obj_name or ident or actor
    else:
        title_label = obj_name or actor or ident or "item"

    if family in ("dashboard", "question", "collection", "database", "alert", "subscription", "user", "group"):
        title_out = f"Metabase {family} {verb}: {title_label}"
    elif event == "login-failed":
        title_out = f"Metabase login failed: {actor or 'unknown user'}"
    elif event == "login-success":
        title_out = f"Metabase login: {actor or 'unknown user'}"
    else:
        title_out = f"Metabase {verb}: {title_label}"

    if family in ("dashboard", "question", "collection", "database", "alert", "subscription"):
        project = obj_name or coll_name or title_label
    elif family == "user":
        project = title_label
    elif event in ("login-failed", "login-success"):
        project = actor or "Metabase auth"
    else:
        project = obj_name or coll_name or actor or title_label

    bits = []
    if raw:
        bits.append(f"event={raw}")
    if coll_name:
        bits.append(f"collection={coll_name}")
    if ident:
        bits.append(f"id={ident}")
    if actor:
        bits.append(f"user={actor}")
    if error_txt:
        bits.append(f"error={error_txt}")
    body = _text(" | ".join(bits), 220)

    return {
        "source": "metabase",
        "event": event,
        "severity": severity,
        "title": title_out[:160],
        "body": body,
        "project": _text(project, 120),
        "actor": actor,
        "url": "",
    }
