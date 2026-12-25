"""Shared validation and timestamps for HTTP and background jobs."""
from datetime import datetime, timezone


def now():
    return datetime.now(timezone.utc).isoformat()


class Problem(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message


def text(value, name, maximum=500, required=True):
    if not isinstance(value, str) or len(value.strip()) > maximum or (required and not value.strip()):
        raise Problem(400, f"{name}不能为空，且不能超过 {maximum} 字")
    return value.strip()
