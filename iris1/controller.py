"""One Chrome native port owns one listening session."""

import fcntl
import json
import re
import struct
import subprocess
import sys
import threading
from pathlib import Path

import speech
from routing import HELP, match, route
from store import Store
from virtual_keyboard import Keyboard

ROOT = Path(__file__).resolve().parent
RECORDER = [
    "/usr/bin/pw-record",
    "--rate=16000",
    "--channels=1",
    "--format=s16",
    "--raw",
    "-",
]


def emit(message):
    data = json.dumps(message).encode()
    sys.stdout.buffer.write(struct.pack("=I", len(data)) + data)
    sys.stdout.buffer.flush()


class Session:
    """Resume a single local operation only on its matching receipt."""

    def __init__(self, store, keyboard, boundary=lambda text: None):
        self.store, self.keyboard, self.boundary = store, keyboard, boundary
        self.lock = threading.RLock()
        self.epoch = self.request = self.step = 0
        self.awake = True
        self.started = 0
        self.utterance = 0
        self.answer_step = None
        self.auto_pending = False
        self.task = self.waiting = self.timer = None
        self.drafts = []
        self.dismissals = set()
        self.paused = False

    def status(self, state="listening", note=""):
        emit(
            {
                "state": state,
                "help": HELP if state == "help" else note,
                "request": self.request,
                "auto": self.store.auto_send,
                "keys": self.keyboard is not None,
            }
        )

    def reset(self):
        if self.timer:
            self.timer.cancel()
        self.task = self.timer = self.waiting = None
        self.paused = False
        self.auto_pending = False
        self.request += 1
        emit({"reset": self.request})

    def control(self, action):
        with self.lock:
            if isinstance(action, dict):
                if "auto" in action:
                    self.store.auto_send = action["auto"]
                    self.reset()
                    self.status("listening" if self.awake else "standby")
                elif action.get("step") == self.step and self.waiting == "browser":
                    self.advance(action.get("result") or {})
                return
            self.epoch += 1
            self.reset()
            if action == "wake":
                self.awake = True
            self.status(
                ("listening" if action == "wake" else "stopped")
                if self.awake
                else "standby"
            )

    def onset(self, epoch, started):
        with self.lock:
            if epoch == self.epoch:
                self.started = started
                self.utterance += 1
                self.answer_step = self.step if self.waiting == "reply" else None
                emit({"onset": started})
                if self.auto_pending:
                    self.reset()
                    self.status(note="Auto-send cancelled")

    def report(self, epoch, transcript):
        with self.lock:
            if epoch != self.epoch:
                return
            if transcript is None:
                self.status("listening" if self.awake else "standby")
                return
            intent = route(transcript, self.awake, pending=self.waiting == "reply")
            if (
                intent
                and self.answer_step is not None
                and (self.answer_step != self.step or self.waiting != "reply")
                and intent.state not in ("stopped", "standby")
            ):
                return
            if not intent:
                return
            was_awake = self.awake
            self.awake = intent.state != "standby"
            if intent.state == "reply":
                if self.answer_step != self.step:
                    return
                answer = intent.command
                if answer in ("wait", "hold on", "resume"):
                    self.paused = answer != "resume"
                    self.status(
                        "question",
                        "Paused. Say Resume." if self.paused else self.question,
                    )
                elif answer in ("cancel", "cancel all", "back", "no", "escape"):
                    self.reset()
                    self.status(note="Cancelled")
                elif not self.paused:
                    self.advance(answer)
                return
            self.reset()
            if intent.state in ("standby", "listening", "stopped"):
                self.status(intent.state)
                return
            self.task = self.execute(intent, was_awake)
            self.advance(None)

    def timeout(self, step):
        with self.lock:
            if step != self.step or not self.task:
                return
            if self.waiting == "countdown":
                self.advance(None)
            else:
                self.reset()
                self.status(note="Timed out. Check the page before retrying.")

    def advance(self, value):
        if self.timer:
            self.timer.cancel()
        try:
            action = self.task.send(value)
        except StopIteration as done:
            self.reset()
            if done.value == "help":
                self.status("help")
            else:
                self.status(note=done.value or "")
            return
        self.step += 1
        self.waiting = action["op"]
        if self.waiting == "reply":
            self.question = action["question"]
            self.status("question", self.question)
        elif self.waiting == "countdown":
            self.status("countdown", "Sending in two seconds. Say Wait to cancel.")
        else:
            self.waiting = "browser"
            emit(dict(request=self.request, step=self.step, **action))
        self.timer = threading.Timer(
            2 if self.waiting == "countdown" else 30, self.timeout, [self.step]
        )
        self.timer.daemon = True
        self.timer.start()

    def execute(self, initial, awake):
        # A failed capture can still handle Help and retain spoken text.
        utterance = self.utterance
        # Retain provisional prose if another transcript interrupts capture.
        # A scoped alias can still claim it once the origin is known.
        provisional = initial.state == "insert" or initial.prose
        if provisional:
            self.drafts.append(initial.transcript if initial.prose else initial.command)
        view = yield {"op": "capture", "started": self.started}
        if provisional:
            self.drafts.pop()
        intent = route(
            initial.transcript,
            awake,
            lambda phrase: self.store.alias(view.get("scope", ""), phrase),
        )
        op, arg = intent.state, intent.command
        if op == "help":
            return "help"
        if op == "clarify":
            answer = yield {
                "op": "reply",
                "question": "Focus the main editor in this tab? Say Yes or Cancel.",
            }
            if answer not in ("yes", "ok", "okay"):
                return "Cancelled"
            op = "main"
        if op in ("cancel", "correction"):
            return {
                "cancel": "Cancelled",
                "correction": "No learned correction available.",
            }[op]
        if op == "recover":
            if not self.drafts:
                return "No saved draft."
            op, arg = "insert", self.drafts[-1]
        if op in (
            "destination",
            "focus",
            "main",
            "hide",
            "close",
            "toggle",
            "click",
            "select",
        ):
            rows = view.get("rows", [])
            if op == "main":
                arg = "main"
            if op == "destination":
                rows = [r for r in rows if r["field"]]
                op = "focus"
            compatible = [r for r in rows if op in r["ops"]]
            row = match(arg, compatible, ambiguous=False)
            # A repeated dismissal must still be safe after unmount.
            dismissal = (view.get("scope"), arg)
            if op in ("hide", "close") and row:
                self.dismissals.add(dismissal)
            if (
                row is None
                and intent.prose
                and not (op == "hide" and dismissal in self.dismissals)
            ):
                op, arg = "insert", intent.transcript
            elif not row:
                if op in ("hide", "close"):
                    return "No unique safe dismissal available."
                op = "boundary"
            else:
                arg = row["id"]
        if op == "boundary":
            if self.boundary(intent.transcript) != "dictate":
                if intent.state in ("main", "clarify"):
                    # Keep subsequent dictation out of an unresolved editor.
                    result = yield {"op": "main"}
                    return result.get("note", "Choose an editor before dictating.")
                if intent.state in ("destination", "focus"):
                    return "No unique focus destination. Try a more specific name."
                return "Unresolved command. Try a more specific name."
            op, arg = "insert", intent.transcript
        if op == "insert":
            if intent.state != "recover":
                self.drafts.append(arg)
            receipt = yield {"op": "insert", "text": arg}
            if not receipt.get("inserted"):
                return "Insertion unverified. Check the editor, then say Recover draft."
            self.drafts.pop()
            if (
                intent.state == "recover"
                or self.utterance != utterance
                or not self.store.auto_send
            ):
                return "Inserted"
            if not self.keyboard:
                return "Inserted. Keyboard unavailable."
            self.auto_pending = True
            yield {"op": "countdown"}
            op = "auto"
        if op in ("escape", "undo", "redo", "send", "auto", "key"):
            key = {
                "escape": "Escape",
                "undo": "Ctrl+Z",
                "redo": "Ctrl+Shift+Z",
                "send": "Enter",
                "auto": "Enter",
            }.get(op, arg)
            if not self.keyboard:
                return "Keyboard unavailable. Draft retained."
            ordinary = re.fullmatch(
                r"Tab|Shift\+Tab|Escape|Ctrl\+C|Ctrl\+Z|Ctrl\+Shift\+Z|[A-Z0-9]|Arrow\w+",
                key,
            )
            action = {
                "op": "key",
                "key": key,
                "mode": op,
                "review": op not in ("send", "auto") and not ordinary,
            }
        else:
            action = {"op": op, "target": arg}
        result = yield action
        confirmed = bool(result.get("confirm"))
        if confirmed:
            question = "Review the highlighted action. Say Yes or Cancel."
            if op == "main":
                question = (
                    f"Focus the highlighted editor ({result['position']} of {result['count']} in page order)? "
                    "Say Yes or Cancel."
                )
            answer = yield {"op": "reply", "question": question}
            if answer not in ("yes", "ok", "okay"):
                return "Cancelled"
            result = yield dict(**action, confirmed=True)
        if result.get("expires") and action["op"] == "key":
            try:
                status = self.keyboard.press(
                    {"key": key, "expires": result["expires"], "confirmed": confirmed}
                )
            except OSError:
                status = "unknown"
            if status != "pressed":
                return "Key not verified. Check the page."
            result = yield {"op": "effect"}
        return result.get("note", "Target changed or unavailable. Check the page.")


def controls(session, recorder):
    try:
        with open(0, "rb", closefd=False) as pipe:
            while len(header := pipe.read(4)) == 4:
                (size,) = struct.unpack("=I", header)
                if size > 1024 * 1024:
                    break
                session.control(json.loads(pipe.read(size)))
    finally:
        recorder.terminate()


def main(recorder=RECORDER, keyboard_factory=Keyboard):
    with (ROOT / "listener.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            keyboard = keyboard_factory()
        except (ImportError, OSError):
            keyboard = None
        session = Session(Store(ROOT / "iris.sqlite3"), keyboard)
        with subprocess.Popen(
            recorder, stdout=subprocess.PIPE, stdin=subprocess.DEVNULL
        ) as proc:
            threading.Thread(target=controls, args=(session, proc), daemon=True).start()
            try:
                speech.listen(
                    proc.stdout,
                    ROOT / "models",
                    lambda: session.epoch,
                    session.report,
                    session.onset,
                )
            finally:
                proc.terminate()


if __name__ == "__main__":
    main()
