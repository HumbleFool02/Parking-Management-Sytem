"""Small helpers for HTMX requests and toast messages."""
import json

from flask import make_response, request


def is_htmx() -> bool:
    return request.headers.get("HX-Request") == "true"


def with_toast(body, message: str, level: str = "success", status: int = 200):
    """Return an HTMX response that also pops a toast (see static/js/app.js)."""
    response = make_response(body, status)
    response.headers["HX-Trigger"] = json.dumps({"toast": {"message": message, "level": level}})
    return response


def format_duration(seconds: int | float | None) -> str:
    """45 -> "45s", 185 -> "3m 05s", 3720 -> "1h 02m"."""
    if seconds is None:
        return ""
    seconds = int(seconds)
    if seconds < 60:
        return f"{seconds}s"
    minutes, seconds = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes}m {seconds:02d}s"
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes:02d}m"
