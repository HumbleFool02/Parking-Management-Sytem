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
