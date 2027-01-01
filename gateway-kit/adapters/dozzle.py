"""Dozzle 适配器：/healthcheck 健康检查 + 容器/日志/用户/登录/配置/告警 webhook 事件归一化。"""

import re

name = "dozzle"


def health_url(upstream: str) -> str:
    base = str(upstream or "").rstrip("/")
    return f"{base}/healthcheck" if base else ""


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
    if "container" in low or "docker" in low:
        if any(w in low for w in ("oom", "died", "die", "crash", "kill")):
            return "container-crashed", "high"
        if any(w in low for w in ("fail", "error", "unhealthy")):
            return "container-error", "high"
        if "restart" in low:
            return "container-restarted", "medium"
        if any(w in low for w in ("stop", "exit", "shutdown", "unhealthy")):
            return "container-stopped", "medium"
        if any(w in low for w in ("destroy", "delete", "remove")):
            return "container-destroyed", "medium"
        if "pause" in low:
            return "container-paused", "low"
        if any(w in low for w in ("unpause", "resume")):
            return "container-resumed", "low"
        if any(w in low for w in ("start", "up", "run", "recover", "online")):
            return "container-started", "low"
        if any(w in low for w in ("create", "add", "new")):
            return "container-created", "low"
        return "container-event", "medium"
    if "log" in low:
        if any(w in low for w in ("fail", "error")):
            return "log-error", "high"
        if any(w in low for w in ("view", "tail", "stream", "read", "open")):
            return "log-viewed", "low"
        return "log-event", "medium"
    if "alert" in low or "notification" in low:
        if any(w in low for w in ("fail", "error")):
            return "alert-failed", "high"
        if any(w in low for w in ("trigger", "fire", "send")):
            return "alert-triggered", "medium"
        return "alert-event", "medium"
    if "user" in low or "account" in low:
        if any(w in low for w in ("delete", "remove", "disable")):
            return "user-deleted", "high"
        if any(w in low for w in ("create", "add", "new")):
            return "user-created", "medium"
        return "user-updated", "medium"
    if "config" in low or "setting" in low or "acl" in low:
        if any(w in low for w in ("fail", "error")):
            return "config-error", "high"
        return "config-updated", "low"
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
        return {"source": "dozzle", "event": "unknown", "severity": "medium",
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
    container = _dict(payload, "container") or _dict(data, "container")
    user_obj = payload.get("user") if isinstance(payload.get("user"), dict) else (data.get("user") if isinstance(data.get("user"), dict) else {})
    if not data:
        data = payload

    container_name = _text(container.get("name") or payload.get("container_name") or data.get("container_name") or "", 120)
    image = _text(container.get("image") or payload.get("image") or data.get("image") or "", 140)
    host = _text(container.get("host") or payload.get("host") or data.get("host") or "", 80)
    actor_raw = payload.get("actor") or payload.get("username")
    if not actor_raw and isinstance(payload.get("user"), str):
        actor_raw = payload.get("user")
    if not actor_raw and isinstance(data.get("user"), str):
        actor_raw = data.get("user")
    actor = _text(actor_raw or data.get("username") or "", 80)
    if not actor and user_obj:
        actor = _text(user_obj.get("name") or user_obj.get("username") or user_obj.get("email") or "", 80)
    ident = _text(container.get("id") or payload.get("id") or data.get("id") or "", 60)
    error_txt = _text(payload.get("error") or payload.get("message") or data.get("error") or "", 140)

    event, severity = _classify(category, action, raw)
    family, _, verb = event.partition("-")
    if family in ("container", "log"):
        title_label = container_name or ident or actor
    elif family == "user":
        title_label = actor or ident
    else:
        title_label = actor or container_name or ident or _text(payload.get("name") or "", 80) or "item"

    if family in ("container", "log", "user", "alert"):
        title_out = f"Dozzle {family} {verb}: {title_label}"
    elif event == "login-failed":
        title_out = f"Dozzle login failed: {actor or 'unknown user'}"
    elif event == "login-success":
        title_out = f"Dozzle login: {actor or 'unknown user'}"
    else:
        title_out = f"Dozzle {verb}: {title_label}"

    if family in ("container", "log"):
        project = container_name or host or title_label
    elif family == "user":
        project = title_label
    elif event in ("login-failed", "login-success"):
        project = actor or "Dozzle auth"
    else:
        project = container_name or actor or title_label

    bits = []
    if raw:
        bits.append(f"event={raw}")
    if container_name:
        bits.append(f"container={container_name}")
    if image:
        bits.append(f"image={image}")
    if host:
        bits.append(f"host={host}")
    if ident:
        bits.append(f"id={ident}")
    if actor:
        bits.append(f"user={actor}")
    if error_txt:
        bits.append(f"error={error_txt}")
    body = _text(" | ".join(bits), 220)

    return {
        "source": "dozzle",
        "event": event,
        "severity": severity,
        "title": title_out[:160],
        "body": body,
        "project": _text(project, 120),
        "actor": actor,
        "url": "",
    }
