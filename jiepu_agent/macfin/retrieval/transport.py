"""Rate-limited HTTP with finite work budgets and raw-response audit files."""
import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import httpx


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def write_json(path, value):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")


class OnlineHTTP:
    def __init__(self, audit_dir, *, timeout=30, budget=180, client=None, cache_dir=None, cache_ttl=86400, interval=1):
        self.audit_dir = Path(audit_dir)
        self.timeout = timeout
        self.deadline = time.monotonic() + budget
        self.client = client or httpx.Client(follow_redirects=True, headers={"User-Agent": "Jiepu-Spectral-Retrieval/1.0"})
        self.owned_client = client is None
        self.cache_dir = Path(cache_dir) if cache_dir else None
        self.cache_ttl = cache_ttl
        self.interval = interval
        self.last_request = {}
        self.events = []

    def close(self):
        if self.owned_client:
            self.client.close()

    def remaining(self):
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("Per-source retrieval time budget exhausted")
        return remaining

    def request(self, method, url, *, params=None, payload=None, cache=True):
        request = dict(method=method, url=url, params=params, json=payload)
        key = digest(request)
        cache_path = self.cache_dir / (key + ".json") if self.cache_dir else None
        event = dict(request=request, timestamp_utc=datetime.now(timezone.utc).isoformat(), cached=False, attempts=[])
        started = time.monotonic()
        try:
            self.remaining()
            data = None
            if cache and cache_path and cache_path.is_file() and time.time() - cache_path.stat().st_mtime <= self.cache_ttl:
                try:
                    saved = json.loads(cache_path.read_text(encoding="utf-8"))
                    if saved["request"] == request:
                        data = saved["response"]
                        event.update(cached=True, fetched_at_utc=saved.get("fetched_at_utc"))
                except (OSError, ValueError, KeyError):
                    pass
            if data is None:
                host = urlparse(url).netloc
                for attempt in range(2):
                    wait = max(0, self.interval - (time.monotonic() - self.last_request.get(host, 0)))
                    if wait:
                        time.sleep(min(wait, self.remaining()))
                    remaining = self.remaining()
                    self.last_request[host] = time.monotonic()
                    try:
                        response = self.client.request(method, url, params=params, json=payload,
                                                       timeout=min(self.timeout, remaining))
                    except httpx.TransportError as exc:
                        event["attempts"].append(dict(error=f"{type(exc).__name__}: {exc}"))
                        if attempt == 0 and method == "GET":
                            time.sleep(min(2, self.remaining()))
                            continue
                        raise
                    event["http_status"] = response.status_code
                    event["attempts"].append(dict(http_status=response.status_code))
                    if response.status_code in (429, 500, 502, 503, 504) and attempt == 0 and method == "GET":
                        try:
                            delay = float(response.headers.get("Retry-After", 2))
                        except ValueError:
                            delay = 2
                        time.sleep(min(max(0, delay), 5, self.remaining()))
                        continue
                    response.raise_for_status()
                    data = response.json()
                    break
                event["fetched_at_utc"] = datetime.now(timezone.utc).isoformat()
                if cache and cache_path:
                    write_json(cache_path, dict(request=request, response=data, fetched_at_utc=event["fetched_at_utc"]))
            event["response"] = data
            return data
        except Exception as exc:
            event["error"] = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            event["elapsed_seconds"] = round(time.monotonic() - started, 3)
            self.events.append(event)
            write_json(self.audit_dir / f"{len(self.events):04d}-{key[:12]}.json", event)
