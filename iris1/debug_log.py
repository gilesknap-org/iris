"""Private, opt-in diagnostics for the running native host."""

import json
import os
import threading
import time
from datetime import UTC, datetime

import haiku


def clean(value):
    if isinstance(value, dict):
        if value.get("type") == "image":
            return {"type": "image", "source": "[omitted]"}
        return {
            k: clean(v)
            for k, v in value.items()
            if k.lower() not in {"image", "authorization", "x-api-key"}
        }
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value]
    return value if haiku.safe(value) else "[withheld]"


class DebugLog:
    def __init__(self, root, build):
        self.folder = root / "debug"
        self.build = build
        self.worker = "unknown"
        self.lock = threading.RLock()
        self.enabled = False
        self.generation = 0
        try:
            self.prune()
        except OSError:
            pass

    def prune(self, *, delete=False):
        files = sorted(self.folder.glob("voice-*.jsonl"))
        cutoff = time.time() - 7 * 86400
        for path in files[:]:
            if delete or path.stat().st_mtime < cutoff:
                path.unlink()
                files.remove(path)
        return files

    def configure(self, enabled, *, delete=False):
        with self.lock:
            self.generation += 1
            self.enabled = enabled is True and not delete
            try:
                self.prune(delete=delete)
                if self.enabled:
                    self.folder.mkdir(mode=0o700, exist_ok=True)
                    self.write("enabled")
                return self.enabled == (enabled is True)
            except OSError:
                self.enabled = False
                return False

    def write(self, event, **fields):
        with self.lock:
            if not self.enabled:
                return
            try:
                now = datetime.now(UTC)
                entry = dict(
                    time=now.isoformat(),
                    host=self.build,
                    worker=self.worker,
                    event=event,
                    **clean(fields),
                )
                line = (json.dumps(entry, ensure_ascii=False) + "\n").encode()
                if len(line) > 100_000_000:
                    return
                files = self.prune()
                size = sum(p.stat().st_size for p in files)
                while files and size + len(line) > 100_000_000:
                    oldest = files.pop(0)
                    size -= oldest.stat().st_size
                    oldest.unlink()
                path = self.folder / f"voice-{now:%Y%m%d-%H}.jsonl"
                fd = os.open(
                    path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600
                )
                with os.fdopen(fd, "ab") as stream:
                    stream.write(line)
            except (OSError, TypeError, ValueError, RecursionError):
                # Logging must never cause an action to fail or be repeated.
                self.enabled = False

    def decision_logger(self, request):
        with self.lock:
            if not self.enabled:
                return None
            generation = self.generation

        def record(**fields):
            with self.lock:
                if generation == self.generation:
                    self.write("jev_decision", request=request, **fields)

        return record

    def wrap(self, transport, request):
        if not self.enabled:
            return transport
        generation = self.generation

        def send(body):
            with self.lock:
                if generation == self.generation:
                    self.write("haiku_request", request=request, body=body)
            start = time.monotonic()
            try:
                response = transport(body)
            except Exception as exc:
                with self.lock:
                    if generation == self.generation:
                        self.write(
                            "haiku_error", request=request, error=type(exc).__name__
                        )
                raise
            with self.lock:
                if generation == self.generation:
                    self.write(
                        "haiku_response",
                        request=request,
                        elapsedMs=round((time.monotonic() - start) * 1000),
                        blocks=[
                            b
                            for b in response
                            if isinstance(b, dict)
                            and b.get("type") in ("text", "tool_use")
                        ]
                        if isinstance(response, list)
                        else [],
                    )
            return response

        return send
