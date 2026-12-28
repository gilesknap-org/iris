"""Opt-in event log shared by pytest and the disposable native host."""

import json
import time


def without_images(value):
    if isinstance(value, dict):
        if value.get("type") == "image":
            return {"type": "image", "source": "[omitted]"}
        return {
            k: "[omitted]" if k == "image" else without_images(v)
            for k, v in value.items()
        }
    if isinstance(value, (tuple, list)):
        return [without_images(v) for v in value]
    return value


def trace(path, event, data):
    if path is None:
        return
    entry = {"time": time.time(), "event": event, "data": without_images(data)}
    # Append immediately. A failed test may terminate the host mid-dialogue.
    with path.open("ab", buffering=0) as stream:
        stream.write((json.dumps(entry, ensure_ascii=False) + "\n").encode())
