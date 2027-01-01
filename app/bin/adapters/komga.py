"""Komga 适配器：/actuator/health 健康检查 + 扫描/书籍/系列/阅读列表/收藏/阅读进度/用户/登录 webhook 事件归一化。"""

import re

name = "komga"


def health_url(upstream: str) -> str:
    base = str(upstream or "").rstrip("/")
    return f"{base}/actuator/health" if base else ""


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
    if "scan" in low or "library" in low:
        if any(w in low for w in ("fail", "error")):
            return "scan-failed", "high"
        if any(w in low for w in ("complete", "done", "finish")):
            return "scan-completed", "low"
        if any(w in low for w in ("start", "begin", "run")):
            return "scan-started", "low"
        return "scan-event", "medium"
    if "readlist" in low or "readinglist" in low or "reading-list" in low:
        if any(w in low for w in ("delete", "remove")):
            return "readlist-deleted", "medium"
        if any(w in low for w in ("create", "add", "new")):
            return "readlist-created", "low"
        return "readlist-updated", "low"
    if "collection" in low:
        if any(w in low for w in ("delete", "remove")):
            return "collection-deleted", "medium"
        if any(w in low for w in ("create", "add", "new")):
            return "collection-created", "low"
        return "collection-updated", "low"
    if "book" in low:
        if any(w in low for w in ("fail", "error")):
            return "book-error", "high"
        if any(w in low for w in ("delete", "remove")):
            return "book-deleted", "medium"
        if any(w in low for w in ("create", "add", "new", "import")):
            return "book-added", "low"
        if any(w in low for w in ("update", "edit", "change", "metadata")):
            return "book-updated", "low"
        return "book-event", "medium"
    if "series" in low:
        if any(w in low for w in ("fail", "error")):
            return "series-error", "high"
        if any(w in low for w in ("delete", "remove")):
            return "series-deleted", "medium"
        if any(w in low for w in ("create", "add", "new")):
            return "series-added", "low"
        if any(w in low for w in ("update", "edit", "change")):
            return "series-updated", "low"
        return "series-event", "medium"
    if "progress" in low or "read" in low:
        return "read-progress", "low"
    if "config" in low or "settings" in low or "server" in low:
        if any(w in low for w in ("fail", "error")):
            return "config-error", "high"
        return "config-updated", "low"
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
        return {"source": "komga", "event": "unknown", "severity": "medium",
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
    library = _dict(payload, "library") or _dict(data, "library")
    book = _dict(payload, "book") or _dict(data, "book")
    series = _dict(payload, "series") or _dict(data, "series")
    readlist = _dict(payload, "readlist", "readingList", "reading_list") or _dict(data, "readlist", "readingList", "reading_list")
    collection = _dict(payload, "collection") or _dict(data, "collection")
    user_obj = payload.get("user") if isinstance(payload.get("user"), dict) else (data.get("user") if isinstance(data.get("user"), dict) else {})
    if not data:
        data = payload

    library_name = _text(library.get("name") or payload.get("library_name") or "", 120)
    book_name = _text(book.get("name") or book.get("title") or payload.get("book_name") or "", 140)
    book_series = _text(book.get("series") or book.get("seriesTitle") or payload.get("series_name") or "", 120)
    series_name = _text(series.get("name") or series.get("title") or payload.get("series_name") or "", 120)
    readlist_name = _text(readlist.get("name") or payload.get("readlist_name") or "", 120)
    collection_name = _text(collection.get("name") or payload.get("collection_name") or "", 120)
    actor_raw = payload.get("actor") or payload.get("username")
    if not actor_raw and isinstance(payload.get("user"), str):
        actor_raw = payload.get("user")
    if not actor_raw and isinstance(data.get("user"), str):
        actor_raw = data.get("user")
    actor = _text(actor_raw or data.get("username") or "", 80)
    if not actor and user_obj:
        actor = _text(user_obj.get("name") or user_obj.get("username") or user_obj.get("email") or "", 80)
    ident = _text(payload.get("id") or data.get("id") or "", 60)
    count_val = payload.get("count") if payload.get("count") is not None else (library.get("count") if library.get("count") is not None else (data.get("count") if data.get("count") is not None else None))
    error_txt = _text(payload.get("error") or payload.get("message") or data.get("error") or "", 140)

    event, severity = _classify(category, action, raw)
    family, _, verb = event.partition("-")
    if family == "scan":
        title_label = library_name or book_name or ident or "library"
    elif family == "book":
        title_label = book_name or ident
    elif family == "series":
        title_label = series_name or ident
    elif family == "readlist":
        title_label = readlist_name or ident
    elif family == "collection":
        title_label = collection_name or ident
    elif family == "read":
        title_label = book_name or actor or ident
    elif family == "user":
        title_label = actor or ident
    else:
        title_label = actor or book_name or library_name or ident or _text(payload.get("name") or "", 80) or "item"

    if family in ("scan", "book", "series", "readlist", "collection", "user"):
        title_out = f"Komga {family} {verb}: {title_label}"
    elif event == "read-progress":
        title_out = f"Komga read progress: {title_label}"
    elif event == "login-failed":
        title_out = f"Komga login failed: {actor or 'unknown user'}"
    elif event == "login-success":
        title_out = f"Komga login: {actor or 'unknown user'}"
    else:
        title_out = f"Komga {verb}: {title_label}"

    if family == "book":
        project = book_series or library_name or title_label
    elif family in ("scan", "series", "read", "readlist", "collection"):
        project = library_name or book_series or series_name or title_label
    elif event in ("login-failed", "login-success"):
        project = actor or "Komga auth"
    elif family == "user":
        project = title_label
    else:
        project = library_name or title_label

    bits = []
    if raw:
        bits.append(f"event={raw}")
    if library_name:
        bits.append(f"library={library_name}")
    if book_series and book_series != title_label:
        bits.append(f"series={book_series}")
    elif series_name and series_name != title_label:
        bits.append(f"series={series_name}")
    if count_val is not None:
        bits.append(f"count={count_val}")
    if ident:
        bits.append(f"id={ident}")
    if actor:
        bits.append(f"user={actor}")
    if error_txt:
        bits.append(f"error={error_txt}")
    body = _text(" | ".join(bits), 220)

    return {
        "source": "komga",
        "event": event,
        "severity": severity,
        "title": title_out[:160],
        "body": body,
        "project": _text(project, 120),
        "actor": actor,
        "url": "",
    }
