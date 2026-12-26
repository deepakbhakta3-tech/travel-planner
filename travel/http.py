"""One place for every outside call: timeouts, a database cache, and errors that never contain keys."""
import hashlib
import json

import requests

from . import db

AGENT = "travel-planner-portfolio/1.0"


class ProviderError(Exception):
    """A data source could not answer. The message is safe to show to the user."""


def fetch(source: str, url: str, *, params=None, body=None, form=None, headers=None, secret=None, ttl_hours=0, timeout=20) -> dict:
    """Return parsed JSON. `secret` params are sent but kept out of the cache key and error text."""
    key = hashlib.sha256(json.dumps([url, params, body, form], sort_keys=True, default=str).encode()).hexdigest()
    if ttl_hours and (hit := db.cache_get(key, ttl_hours)) is not None:
        return hit
    try:
        r = requests.request("POST" if body or form else "GET", url, params=(params or {}) | (secret or {}),
                             json=body, data=form, headers={"User-Agent": AGENT} | (headers or {}), timeout=timeout)
    except requests.RequestException as e:
        # str(e) can hold the full URL with the API key, so only the error type is reported
        raise ProviderError(f"{source} could not be reached ({type(e).__name__}).") from None
    if r.status_code in (401, 403):
        raise ProviderError(f"{source} refused the request. Check the API key and that the API is enabled.")
    if r.status_code == 429:
        raise ProviderError(f"{source} limit reached. Try again later.")
    if not r.ok:
        raise ProviderError(f"{source} returned error {r.status_code}.")
    try:
        data = r.json()
    except ValueError:
        raise ProviderError(f"{source} sent an unreadable reply.") from None
    if ttl_hours:
        db.cache_put(key, data)
    return data
