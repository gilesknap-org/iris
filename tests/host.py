"""Native messaging entry point for a single disposable browser."""

import hashlib
import http.client
import json
import sys
import time
from pathlib import Path

from voice_trace import trace, without_images

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "iris1"))
import controller
import haiku
import jev
from virtual_keyboard import KEYS, MODIFIERS, Keyboard

root = Path(sys.argv[1])
mode = sys.argv[2]
controller.ROOT = root
# A scenario can restart the native host. Resume this test’s recording
# and replay position across reconnects in the same disposable profile.
calls_path = root / "calls"
calls = json.loads(calls_path.read_text()) if calls_path.exists() else []


log = root / "voice.jsonl" if (root / "voice.jsonl").exists() else None
if log:

    class TracedSession(controller.Session):
        def report(self, epoch, transcript):
            if transcript is not None:
                trace(log, "recognised", transcript)
            return super().report(epoch, transcript)

        def control(self, action):
            trace(log, "extension_to_host", action)
            return super().control(action)

    emit = controller.emit

    def traced_emit(message):
        trace(log, "host_to_extension", message)
        return emit(message)

    controller.Session = TracedSession
    controller.emit = traced_emit


def transport(body):
    trace(log, "haiku_request", body)
    try:
        response = exchange(body)
    except Exception as error:
        trace(log, "transport_error", type(error).__name__)
        raise
    if log:
        trace(
            log,
            "haiku_response",
            [block for block in response if block["type"] in ("text", "tool_use")],
        )
    return response


def decision(body):
    trace(log, "jev_request", body)
    # Let the synthetic link render during the normally instantaneous replay.
    if mode == "replay" and len(calls) == 1 and (root / "delayed-navigation").exists():
        time.sleep(0.2)
    response = exchange(body)
    trace(log, "jev_response", response)
    return response


if len(sys.argv) == 4:
    transport.decision = decision


def mismatch_field(expected, actual):
    # Report only fixed field names and indices. Never log message values,
    # model output or arbitrary keys in CI.
    if expected == actual:
        return "outside stored messages (check prompt, tools or image)"
    for index, (old, new) in enumerate(zip(expected, actual)):
        if old == new:
            continue
        field = f"messages[{index}]"
        before, after = old["content"], new["content"]
        if isinstance(before, str) and isinstance(after, str):
            try:
                before, after = json.loads(before), json.loads(after)
            except ValueError:
                return field
            if isinstance(before, dict) and isinstance(after, dict):
                for key in ("request", "history", "browser", "iris", "receipts"):
                    if before.get(key) != after.get(key):
                        return f"{field}.{key}"
        return field
    return "message count"


def exchange(body):
    # Delay the first model call, including when Jev goes first.
    if (root / "slow-response").exists() and not calls:
        (root / "in-flight").touch()
        time.sleep(6)
    # Lesson failures can fall back to a fixed command. Fail the test even if
    # the browser still reaches its destination after a transport failure.
    failed = root / "transport-error"
    if failed.exists() or (root / "local-only").exists():
        failed.touch()
        raise haiku.Failure("Unexpected model request")
    failed.touch()
    if (root / "forbidden").exists():
        payload = json.dumps(body).lower()
        if any(
            word in payload for word in (root / "forbidden").read_text().splitlines()
        ):
            raise haiku.Failure("Private data in synthetic request")
    digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
    messages = (
        without_images(body["messages"])
        if "messages" in body
        else [{"role": "user", "content": body["state"]}]
    )
    if mode == "replay":
        recording = json.loads((root / "expected").read_text())
        index = len(calls)
        provider = "Jev" if body["model"] == jev.MODEL else "Haiku"
        if index >= len(recording) or digest != recording[index]["sha256"]:
            field = (
                "unexpected extra request"
                if index >= len(recording)
                else mismatch_field(recording[index]["messages"], messages)
            )
            failed.write_text(
                f"{provider} replay mismatch at call {index + 1}: {field}"
            )
            raise haiku.Failure("Synthetic request changed")
        response = recording[index]["response"]
    elif mode in ("record", "live") and body["model"] == jev.MODEL:
        try:
            response = jev.post(body, Path(sys.argv[3]).read_text().strip())
        except (
            OSError,
            http.client.HTTPException,
            LookupError,
            TypeError,
            ValueError,
        ) as exc:
            # Allow a live Haiku fallback. Never record an incomplete exchange.
            if mode == "live":
                failed.rename(root / "jev-error")
                trace(log, "jev_error", type(exc).__name__)
            raise
    elif mode in ("record", "live"):
        response = haiku.post(body)
    else:
        raise haiku.Failure("Unknown test mode")
    calls.append(
        {
            "sha256": digest,
            "messages": messages,
            "response": response,
        }
    )
    # Keep synthetic requests available to the same privacy checks in all
    # modes. Only --record can publish them to the replay fixture.
    calls_path.write_text(json.dumps(calls))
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


class FakeDevice:
    def __init__(self):
        self.held = []

    def write(self, event, code, down):
        with (root / "key-events").open("a") as events:
            print(code, down, file=events)
        if down:
            self.held.append(code)
            if code in KEYS:
                with (root / "key-sent").open("a") as log:
                    print("+".join(self.held), file=log)
        else:
            self.held.remove(code)

    def syn(self):
        pass


class TestKeyboard(Keyboard):
    def __init__(self):
        # Use the real key validation and event sequence without opening uinput.
        self.codes = {name: name for name in MODIFIERS | KEYS}
        self.event = "key"
        self.device = FakeDevice()


controller.main(
    ["/usr/bin/cat", str(root / "audio")],
    TestKeyboard if (root / "simulate-keyboard").exists() else lambda: None,
    transport,
)
