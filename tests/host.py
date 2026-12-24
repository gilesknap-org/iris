"""Native messaging entry point for a single disposable browser."""

import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "iris1"))
import controller
import haiku

root = Path(sys.argv[1])
mode = sys.argv[2]
controller.ROOT = root
calls = []


def transport(body):
    # Lesson failures can fall back to a fixed command. Fail the test even if
    # the browser still reaches its destination after a transport failure.
    failed = root / "transport-error"
    if failed.exists() or (root / "local-only").exists():
        failed.touch()
        raise haiku.Failure("Unexpected model request")
    failed.touch()
    digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
    if mode == "replay":
        expected = json.loads((root / "expected").read_text())[len(calls)]
        if digest != expected["sha256"]:
            raise haiku.Failure("Synthetic request changed")
        response = expected["response"]
    elif mode in ("record", "live"):
        response = haiku.post(body)
    else:
        raise haiku.Failure("Unknown test mode")
    calls.append(
        {"sha256": digest, "messages": body["messages"].copy(), "response": response}
    )
    if mode != "live":
        (root / "calls").write_text(json.dumps(calls))
    (root / "used-model").touch()
    failed.unlink()
    return response


if (root / "aliases").exists():
    db = controller.Store(root / "iris.sqlite3").db
    with db:
        db.executemany(
            "INSERT INTO aliases VALUES (?, ?, ?) ON CONFLICT(scope, phrase) DO NOTHING",
            json.loads((root / "aliases").read_text()),
        )
    db.close()

controller.main(["/usr/bin/cat", str(root / "audio")], lambda: None, transport)
