"""One Chrome native port owns one listening session."""

import fcntl
import json
import re
import sqlite3
import struct
import subprocess
import sys
import threading
import time
from collections import deque
from datetime import UTC, datetime
from pathlib import Path

import dialogue
import haiku
import speech
from commands import Commands
from debug_log import DebugLog
from history import History
from matching import match_command
from routing import (
    BUILTINS,
    STANDALONE,
    Result,
    Scroll,
    match,
    normalize,
    recognize,
    route,
    scroll_followup,
    scroll_target,
)
from store import Store, number_argument
from virtual_keyboard import Keyboard, risky_key

ROOT = Path(__file__).resolve().parent
BUILD = json.loads((ROOT / "extension/manifest.json").read_text())["version"]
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


# Diagnostic notes stay local. Only these short, fixed strings reach a toast.
QUIET = {
    "",
    "Inserted",
    "Focused",
    "Hidden",
    "Opened",
    "Scrolled",
    "Command saved",
    "Already selected",
    "Already hidden",
    "Answer shown",
    "Cancelled",
    "Auto-send cancelled",
    "Dictation removed.",
    "Field cleared.",
    "Navigation requested",
    "Refresh requested",
    "Click issued. Check the result.",
    "Already at the limit.",
    "Field already empty.",
}
TOASTS = {
    "Refresh cancelled.": "Page or focus changed. Refresh cancelled.",
    "Divider didn't move.": "The divider didn't move. Try dragging it manually.",
    "Inserted. Automatic send unavailable.": "Draft inserted. Auto-send unavailable. Check the keyboard.",
    "Key not pressed. Target unavailable.": "Key not pressed. Target unavailable.",
    "Keyboard unavailable. No key pressed.": "Iris keyboard unavailable. No key pressed.",
    "Key delivery unverified.": "Iris couldn't verify the keypress. Check the keyboard.",
    "Scroll pane unavailable.": "Scroll pane unavailable.",
    "No dictation to remove.": "No dictation to remove.",
    "Draft held.": "Focus a text box and say Recover draft.",
    "Insertion unverified. Draft saved locally.": "Check your draft.",
    "Learning unavailable here.": "I can’t learn here.",
    "Private or sensitive request. Kept local.": "Kept private.",
    "Sensitive reply withheld locally.": "Reply kept private.",
    "Timed out. Check the page before retrying.": "Request timed out.",
    "Page unavailable. Try again.": "Page unavailable.",
    "Page unavailable or private.": "Page unavailable.",
    "I couldn’t find that.": "I couldn’t find that.",
    "I can’t do that.": "I can’t do that.",
    "That’s blocked.": "That’s blocked.",
}


def failure_toast(note, actions):
    if note in QUIET:
        return ""
    if actions and actions[-1] in ("missing_receipt", "attempted"):
        return "Interrupted. Check before repeating."
    if note.startswith("Haiku unavailable"):
        return "Service unavailable."
    return TOASTS.get(note, "I couldn’t do that.")


class Session:
    """Resume a single local operation only on its matching receipt."""

    def __init__(self, store, keyboard, boundary=None, *, transport=haiku.post):
        self.store, self.keyboard, self.boundary = store, keyboard, boundary
        self.transport = transport
        self.decision = getattr(transport, "decision", None)
        self.debug = DebugLog(ROOT, BUILD)
        self.history = History(store.disabled, haiku.safe)
        # Wait for the extension's saved preference before retaining any speech.
        self.history.resize(0)
        self.turn = None
        self.scrolling = None
        self.scroll_scope = None
        self.scroll_bounds = None
        self.guide = None
        self.guide_closed = 0
        self.command_edit = self.command_input = None
        self.commands = Commands(store.db)
        self.tool_limit = 15
        self.match_threshold = 1.0  # Until the saved preference arrives.
        self.reply_check = None
        self.actions = []
        self.trace = []
        self.queue = []
        self.questions = deque(maxlen=32)
        self.pending_speech = None
        self.natural = False
        self.lock = threading.RLock()
        self.epoch = self.request = self.step = 0
        self.awake = True
        self.started = 0
        self.busy_at_onset = False
        self.held_send = False
        self.request_start = None
        self.model_calls = 0
        self.utterance = 0
        self.answer_step = self.reply_utterance = None
        self.auto_pending = False
        self.task = self.waiting = self.timer = None
        self.drafts = []

    def status(self, state="listening", note="", *, scroll=0, hint=""):
        timing = {}
        if self.request_start is not None:
            timing = {
                "calls": self.model_calls,
                "elapsedMs": round((time.monotonic() - self.request_start) * 1000),
            }
            if self.task is None or state == "question":
                outcome = {
                    "Click issued. Check the result.": "dispatched",
                    "Answer shown": "answered",
                    "Inserted": "inserted",
                    "Cancelled": "cancelled",
                    "Timed out. Check the page before retrying.": "timeout",
                    "Stopped after 12 tool calls. Check the page.": "limit",
                }.get(note, state)
                self.debug.write(
                    "outcome",
                    request=self.active_request,
                    route=self.route,
                    actions=self.actions,
                    tools=self.trace,
                    error=self.error,
                    outcome=outcome,
                    **timing,
                )
                self.store.record(
                    dict(
                        time=datetime.now(UTC).isoformat(),
                        build=BUILD,
                        worker=self.debug.worker,
                        route=self.route,
                        tools=self.trace,
                        actions=self.actions,
                        error=self.error,
                        outcome="failed" if self.error else outcome,
                        **timing,
                    )
                )
            if self.task is None:
                self.request_start = None
        emit(
            {
                **timing,
                "state": state,
                "scrolling": self.scrolling is not None,
                "help": note,
                "helpScroll": scroll,
                "toast": failure_toast(note, self.actions)
                if state == "listening"
                else hint,
                "trace": list(self.trace),
                "request": self.request,
                "auto": self.store.auto_send,
                "screenshots": self.store.screenshots,
                "keys": self.keyboard is not None,
            }
        )

    def save_pending(self):
        if self.pending_speech:
            self.drafts.append(self.pending_speech)
            self.pending_speech = None

    def may_need_model(self, intent):
        return self.boundary is None and intent.state in (
            "boundary",
            "hide",
            "close",
            "click",
            "toggle",
            "focus",
            "destination",
            "switch",
            "select",
        )

    def interrupt(self):
        self.save_pending()
        self.interrupt_queue()
        self.reset()

    def interrupt_queue(self):
        for intent, *_ in self.queue:
            if intent.state == "insert" or self.may_need_model(intent):
                self.drafts.append(
                    intent.command if intent.state == "insert" else intent.transcript
                )
        self.queue.clear()

    def close_question(self):
        if self.questions and self.questions[-1][1] is None:
            self.questions[-1][1] = time.time_ns() // 1000000

    def open_question(self, step):
        self.close_question()
        self.questions.append([time.time_ns() // 1000000, None, step])

    def reset(self):
        if self.guide is not None:
            self.guide_closed = time.time_ns() // 1000000
            self.guide = None
            self.command_edit = self.command_input = None
        self.close_question()
        self.save_pending()
        self.pending_speech = self.reply_utterance = None
        self.natural = False
        if self.timer:
            self.timer.cancel()
        self.task = self.timer = self.waiting = None
        self.turn = self.reply_check = None
        self.auto_pending = False
        self.request += 1
        emit({"reset": self.request})

    def show_commands(self, action):
        scope = action["commandsFor"]
        document = action["document"]

        def visible():
            rows = []
            for row in self.commands.list_commands(scope):
                key = row["name"]
                if not haiku.safe(key):
                    continue
                # A numbered rename replaces the fixed phrase. Preserve the
                # real parameter in the stored key, including migrated names.
                prefix, _, tail = key.rpartition(" ")
                if (
                    len(row["parameters"]) == 1
                    and tail == "{" + row["parameters"][0] + "}"
                ):
                    rows.append((prefix, row["parameters"][0], key))
                else:
                    rows.append((key, "", key))
            return rows

        rows = visible()
        note = ""
        if action.get("started") is not None:
            if not self.command_input or action["started"] != self.command_input[0]:
                return  # Reply to an edit since cancelled or replaced.
            _, words, pending = self.command_input
            self.command_input = None
            if words in ("save", "forget"):
                if (
                    pending
                    and pending[:2] == (scope, document)
                    and pending[2] in rows
                    and words == pending[3]
                ):
                    try:
                        old = pending[2][2]
                        if words == "forget":
                            self.commands.forget_command(scope, old)
                            note = "Command removed."
                        else:
                            self.commands.rename_command(scope, old, pending[4])
                            note = "Command renamed."
                    except (sqlite3.Error, ValueError):
                        note = "Couldn’t save. Try again."
                    rows = visible()
                else:
                    note = "Nothing changed. Choose a command."
            else:
                note = self.choose_command(scope, document, rows, words)
        emit(
            {
                "document": document,
                "tab": action["tab"],
                "commands": [row[:2] for row in rows],
                "commandNote": note,
            }
        )

    def choose_command(self, scope, document, rows, words):
        match = re.fullmatch(
            r"(rename|correct|forget) (?:command )?(.+?)(?: to (.+))?", words
        )
        index = number_argument(match[2]) if match else None
        if (
            not index
            or len(index) > len(str(len(rows)))
            or not 1 <= int(index) <= len(rows)
        ):
            return "Say a number from the list."
        row = rows[int(index) - 1]
        old, slot, key = row
        suffix = f" [{slot}]" if slot else ""
        name = match[3]
        if match[1] == "forget" and not name:
            reply = "forget"
            prompt = f"Forget “{old}{suffix}”? Say Forget or Cancel."
        elif (
            match[1] != "forget"
            and name
            and haiku.safe(name)
            and route("iris " + name + key[len(old) :], True).state == "boundary"
        ):
            if "{" in old:
                return (
                    "Use a voice request to rename a command with embedded parameters."
                )
            name += key[len(old) :]
            if any(other[2] == name and other != row for other in rows):
                return "Already in use. Choose another name."
            reply = "save"
            prompt = f"“{old}{suffix}” → “{match[3]}{suffix}”. Say Save or Cancel."
        else:
            return "Try “Rename one to …” with a new phrase."
        self.command_edit = scope, document, row, reply, name
        return prompt

    def control(self, action):
        with self.lock:
            if isinstance(action, dict):
                if "workerBuild" in action:
                    self.debug.worker = action["workerBuild"]
                elif "debugMode" in action:
                    ok = self.debug.configure(
                        action["debugMode"], delete=action.get("deleteDebug") is True
                    )
                    if action.get("deleteDebug"):
                        emit({"debugDeleted": ok})
                elif "matchThreshold" in action:
                    percent = action["matchThreshold"]
                    if type(percent) is int and 1 <= percent <= 100:
                        self.match_threshold = percent / 100
                elif "toolLimit" in action:
                    limit = action["toolLimit"]
                    if type(limit) is int and limit > 0:
                        self.tool_limit = limit
                elif "historyLength" in action:
                    previous = self.history.turns.maxlen
                    self.history.resize(action["historyLength"])
                    # A running conversation holds a detached copy of prior turns.
                    if (
                        self.history.turns.maxlen < previous
                        and self.task
                        and self.model_calls
                    ):
                        self.interrupt()
                        self.status(note="History reduced. Request stopped.")
                elif "pageLeft" in action:
                    self.scrolling = None
                elif "commandsFor" in action:
                    if self.guide == "learned commands":
                        self.show_commands(action)
                elif "site" in action:
                    scope = action["site"]
                    if "disabled" in action:
                        self.store.disable(scope, action["disabled"])
                        if action["disabled"]:
                            self.history.exclude(scope)
                        self.interrupt()
                        self.status("listening" if self.awake else "standby")
                    emit({"site": scope, "disabled": self.store.disabled(scope)})
                elif "screenshots" in action:
                    self.store.screenshots = action["screenshots"]
                elif "auto" in action:
                    self.store.auto_send = action["auto"]
                    self.interrupt()
                    self.status("listening" if self.awake else "standby")
                elif action.get("step") == self.step and self.waiting == "browser":
                    result = action.get("result") or {}
                    if self.actions and self.actions[-1] == "attempted":
                        status = result.get("status")
                        self.actions[-1] = (
                            "preview"
                            if result.get("confirm")
                            else status
                            if status
                            in (
                                "changed",
                                "satisfied",
                                "no_effect",
                                "dispatched",
                            )
                            else "inserted"
                            if result.get("inserted")
                            else "missing_receipt"
                            if action.get("result") is None
                            else "empty_receipt"
                            if not result
                            else "unverified"
                        )
                    self.debug.write(
                        "receipt",
                        request=self.request,
                        step=self.step,
                        status=result.get("status"),
                        confirmationRequested=bool(result.get("confirm")),
                        received=bool(result) and not result.get("unreachable"),
                        unreachable=bool(result.get("unreachable")),
                    )
                    self.advance(result)
                return
            self.scrolling = None
            self.epoch += 1
            self.interrupt()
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
                self.busy_at_onset = bool(self.task and not self.auto_pending)
                self.utterance += 1
                self.answer_step = next(
                    (
                        step
                        for opened, closed, step in reversed(self.questions)
                        if opened <= started and (closed is None or started < closed)
                    ),
                    None,
                )
                emit({"onset": started})
                self.held_send = self.auto_pending
                if self.held_send:
                    self.reset()
                    self.status(note="Auto-send cancelled")

    def sustained(self, epoch, started):
        with self.lock:
            if (
                epoch == self.epoch
                and self.awake
                and not self.task
                and not self.busy_at_onset
                and self.answer_step is None
                and self.guide is None
                and not self.scrolling
            ):
                emit({"focusHint": started})

    def report(self, epoch, transcript):
        with self.lock:
            if epoch != self.epoch:
                return
            if transcript is None:
                self.status("listening" if self.awake else "standby")
                return
            local = recognize(transcript, self.store.corrections)
            words, wake, command = local
            # Reserved even inside explicit dictation. Discard this transcript
            # before it can become a reply, a draft, a model request or a send.
            if (self.awake or wake) and " iris abort " in f" {words} ":
                self.debug.write("control", route="abort")
                self.scrolling = None
                self.interrupt()
                self.status("stopped" if self.awake else "standby")
                return
            fresh = bool(wake) or words.startswith("dictate ")
            intent = None
            if (
                self.answer_step is not None
                and self.waiting == "reply"
                and command != "stop"
            ):
                # A reply can itself begin with a wake word or a command.
                intent = Result("reply", transcript, command or "")
            elif self.scrolling and not fresh and command != "stop":
                # Only a complete scroll phrase can override a filler.
                phrase = self.store.alias("scroll", words) or words
                if phrase == "done":
                    intent = route("focus main", True)
                elif followup := scroll_followup(phrase, self.scrolling):
                    intent = Result("scroll", transcript, scroll=followup)
            if not intent:
                if command == "":  # Empty correction. A wake word alone gives None.
                    return
                intent = route(
                    transcript,
                    self.awake,
                    local=local,
                    pending=not fresh and self.answer_step is not None,
                )
            if not intent:
                return
            if intent.state == "hold" and self.held_send:
                return  # This utterance already cancelled the countdown at onset.
            if (
                self.started
                and self.started < self.guide_closed
                and intent.state not in ("standby", "stopped")
            ):
                return  # PCM captured before Help closed, decoded afterwards.
            if self.guide is not None and intent.state not in ("standby", "stopped"):
                if command == "cancel" and (self.command_edit or self.command_input):
                    self.command_edit = self.command_input = None
                    return self.status("help", self.guide)
                back = command == "back" or intent.state == "back"
                if command in ("cancel", "cancel all") or (back and not self.guide):
                    self.reset()
                    self.status()
                else:
                    if self.guide == "learned commands":
                        if command in ("next", "next page", "scroll down"):
                            return self.status("help", self.guide, scroll=1)
                        if command in ("previous", "previous page", "scroll up"):
                            return self.status("help", self.guide, scroll=-1)
                        if command and (
                            command.startswith(("rename ", "correct ", "forget "))
                            or command in ("forget", "save")
                        ):
                            # Resolve against the focused list without broadcasting phrases.
                            self.command_input = (
                                self.started,
                                command,
                                self.command_edit,
                            )
                            self.command_edit = None
                            emit({"editCommands": self.started})
                            return
                    self.command_input = self.command_edit = None
                    if back:
                        self.guide = ""
                    elif not self.guide and command in ("next", "more"):
                        self.guide = "more help"
                    elif intent.state == "help":
                        self.guide = intent.command
                    elif (
                        command
                        and (topic := route("help " + command, True)).state == "help"
                    ):
                        self.guide = topic.command
                    else:
                        hint = (
                            "Try Back or Stop." if self.guide else "Try Next or Stop."
                        )
                        return self.status("help", self.guide, hint=hint)
                    self.status("help", self.guide)
                return
            # The Jev trial can interpret short follow-ups with scroll context.
            # A short miss must not reach dictation or the model, unless it
            # starts with another command word. The current page may still
            # recognise it as an alias or a learned command.
            if (
                self.scrolling
                and not self.decision
                and not fresh
                and (
                    intent.state == "insert"
                    or intent.state == "boundary"
                    and words.startswith("scroll ")
                )
                and len(words.split()) <= 3
                and not self.store.alias(self.scroll_scope, command)
                and command != "remember that"
                and self.commands.resolve(self.scroll_scope, command) is None
            ):
                return
            previous_scroll = self.scrolling
            if not intent.scroll:
                self.scrolling = None
            was_awake = self.awake
            self.awake = intent.state != "standby"
            if intent.state in ("standby", "stopped", "listening"):
                self.debug.write(
                    "control",
                    route=intent.state,
                    heard=transcript
                    if words in {"stop", "iris stop", "iris off", "iris on", "iris"}
                    else None,
                )
                self.interrupt()
                self.status(intent.state)
                return
            if intent.state == "reply" or (
                intent.state == "scroll" and self.waiting == "reply"
            ):
                if self.waiting != "reply" or self.answer_step != self.step:
                    if self.task and intent.command in ("cancel", "cancel all"):
                        self.interrupt()
                        self.status(note="Cancelled")
                    elif self.task and self.reply_utterance:
                        self.drafts.append(transcript)
                    return
                answer = intent.command
                self.reply_utterance = self.utterance
                if self.natural:
                    self.advance(transcript)
                elif answer in ("cancel", "cancel all"):
                    if answer == "cancel all":
                        self.interrupt()
                    else:
                        self.reset()
                    self.status(note="Cancelled")
                    self.drain()
                elif words in ("okay", "ok"):
                    self.advance("yes")
                elif answer == "yes" or self.at_limit:
                    self.advance(answer)
                else:
                    # Not consent. Check the reply's own origin and privacy first.
                    self.advance(transcript, declined=True)
                return
            # A wake-prefixed cancellation or speech during a model call
            # belongs to the active task, never to a subsequent editor.
            during_task = bool(
                self.task or self.busy_at_onset or self.answer_step is not None
            )
            if intent.state in ("cancel", "clear_field") and during_task:
                if not self.task:
                    self.status(note="Task already ended.")
                    return
                self.interrupt()
                self.status(note="Cancelled")
                return
            if move := intent.scroll:
                previous = self.scrolling or Scroll()
                pane = move.pane or previous.pane
                move = Scroll(pane, move.direction, move.size)
                last = move if move.direction else previous
                self.scrolling = Scroll(None, last.direction, last.size)
                intent = Result("scroll", transcript, scroll=move)
            entry = (
                intent,
                was_awake,
                self.started,
                self.utterance,
                previous_scroll,
                during_task,
            )
            if self.task and not fresh:
                self.queue.append(entry)
                return
            if fresh:
                self.interrupt()
            else:
                self.reset()
            self.start(entry)

    def start(self, entry):
        self.active_request = self.request
        self.route = entry[0].state
        self.actions = []
        self.error = None
        self.trace.clear()
        self.request_start = time.monotonic()
        self.model_calls = 0
        self.task = self.execute(*entry)
        self.status("processing")
        self.advance(None)

    def drain(self):
        if self.guide is not None:
            self.interrupt_queue()
        elif self.queue:
            self.start(self.queue.pop(0))

    def network(self, step, conversation, result):
        start = time.monotonic()
        try:
            reply = conversation.next(result)
        except haiku.Failure as exc:
            reply = exc
        except (
            OSError,
            LookupError,
            ValueError,
            TypeError,
            AttributeError,
            OverflowError,
        ):
            reply = haiku.Failure("Invalid or unavailable Haiku response.")
        with self.lock:
            if self.step == step and self.waiting == "network":
                tool = getattr(conversation, "tool", "failed")
                if not isinstance(reply, haiku.Failure):
                    tool, args = reply
                    if tool == "act":
                        op = args["operation"]
                        tool += "." + (op if op in haiku.OPERATIONS else "invalid")
                self.trace.append(
                    f"{tool} {round((time.monotonic() - start) * 1000)}ms"
                )
                self.advance(reply)

    def timeout(self, step):
        with self.lock:
            if step != self.step or not self.task:
                return
            if self.waiting == "countdown":
                self.advance(None)
            else:
                self.reset()
                self.status(note="Timed out. Check the page before retrying.")
                self.drain()

    def advance(self, value, *, declined=False):
        if self.waiting == "reply":
            # Keep the reply window through follow-up processing. Speech
            # split by a pause must not drain into the editor as a new turn.
            self.status("processing")
        if self.timer:
            self.timer.cancel()
        try:
            if isinstance(value, haiku.Failure):
                raise value
            if self.waiting == "reply" and (self.natural or declined):
                self.reply_check = (value, declined)
                action = {"op": "replyCheck", "started": self.started}
            else:
                if self.reply_check is not None:
                    (reply, declined), self.reply_check = self.reply_check, None
                    if (
                        not value.get("ok")
                        or value.get("private") is not False
                        or not value.get("scope")
                        or not dialogue.allowed(self, reply, value)
                    ):
                        raise haiku.Failure("Reply withheld locally.")
                    self.debug.write("reply", request=self.request, heard=reply)
                    self.turn = self.history.begin(reply, value)
                    if declined:
                        self.pending_speech = None
                        # An active dialogue can handle the refusal itself.
                        # A Jev shortcut has already returned to local control.
                        try:
                            action = self.task.throw(dialogue.NotApproved(reply))
                        except dialogue.NotApproved:
                            self.task = self.reconsider(reply, value)
                            action = next(self.task)
                    else:
                        action = self.task.send(reply)
                else:
                    action = self.task.send(value)
            # A queued cancellation can become an editor undo through either
            # Jev or Haiku. Explicit local shortcuts do not involve a model.
            if (
                self.during_task
                and self.model_calls
                and action["op"] == "key"
                and action["key"] in ("Ctrl+Z", "Ctrl+Shift+Z", "Ctrl+Y")
            ):
                raise haiku.Failure("Task already ended.", "stale_task")
        except (
            haiku.Failure,
            KeyError,
            TypeError,
            ValueError,
            OSError,
            OverflowError,
        ) as exc:
            self.error = (
                exc.code if isinstance(exc, haiku.Failure) else "invalid_action"
            )
            self.reset()
            self.status(
                note=str(exc)
                if isinstance(exc, haiku.Failure)
                else "Invalid or failed action. Check the page."
            )
            self.drain()
            return
        except StopIteration as done:
            self.reset()
            if isinstance(done.value, tuple):
                if done.value[0] == "help":
                    self.guide = done.value[1]
                self.status(*done.value)
            else:
                self.status(note=done.value or "")
            self.drain()
            return
        self.step += 1
        self.waiting = action["op"]
        if self.waiting == "reply":
            if not self.questions or self.questions[-1][2] != self.step:
                self.open_question(self.step)
            self.natural = action.get("natural", False)
            self.at_limit = action.get("limit", False)
            if self.model_calls:
                emit({"request": self.request, "progress": 0})
            self.question = action["question"]
            self.status("question", self.question)
        elif self.waiting == "network":
            self.model_calls += 1
            emit(
                {
                    "request": self.request,
                    "progress": self.model_calls,
                    "activity": action["activity"],
                    "preview": action.get("preview"),
                }
            )
            result = action["result"] or {}
            if self.trace and result.get("status") in (
                "changed",
                "satisfied",
                "no_effect",
                "dispatched",
            ):
                self.trace[-1] += " " + result["status"]
            threading.Thread(
                target=self.network,
                args=(self.step, action["conversation"], action["result"]),
                daemon=True,
            ).start()
        elif self.waiting == "countdown":
            self.status("countdown", "Sending in two seconds. Say Wait to cancel.")
        else:
            # A question can be visible before the browser acknowledges it.
            if self.waiting == "notice" and not action.get("final"):
                self.open_question(self.step + 1)
            if self.waiting in (
                "modelAct",
                "replay",
                "cancel",
                "clear_field",
                "insert",
                "key",
                "click",
                "select",
                "toggle",
                "back",
                "forward",
                "previous_tab",
                "next_tab",
            ):
                self.actions.append("attempted")
            self.debug.write(
                "browser", request=self.request, step=self.step, operation=self.waiting
            )
            self.waiting = "browser"
            emit(dict(request=self.request, step=self.step, **action))
        self.timer = threading.Timer(
            2 if self.waiting == "countdown" else 30, self.timeout, [self.step]
        )
        self.timer.daemon = True
        self.timer.start()

    def reconsider(self, reply, view):
        yield {"op": "dismiss"}
        self.route = "model"
        return (
            yield from dialogue.run(
                self,
                reply,
                view,
                failure=(
                    "The speaker was replying to a confirmation, not dictating. "
                    "The previous action was not approved. They may request a different action."
                ),
            )
        )

    def play(self, steps, *, variant=False):
        self.route = "learned"
        start = 0
        while start < len(steps):
            action = {
                "op": "replay",
                "steps": steps,
                "start": start,
                "variant": variant,
            }
            result = yield action
            if result.get("confirm"):
                answer = yield {
                    "op": "reply",
                    "question": "Review the highlighted action. Say Yes or Cancel.",
                }
                if answer != "yes":
                    raise haiku.Failure("Cancelled")
                result = yield {**action, "confirmed": True}
            end = result.get("next", 0)
            if result.get("missing") is True and not variant:
                return {
                    "status": "failed",
                    "completed": start,
                    "error": "Control unavailable before dispatch.",
                }
            if end != start + 1:
                return {"status": "uncertain", "completed": start}
            self.history.record(
                self.turn,
                "replay",
                target=steps[end - 1],
                status=result.get("status", "unverified"),
            )
            start = end
        return {"status": "completed", "completed": start}

    def execute(
        self,
        initial,
        awake,
        started,
        utterance,
        previous_scroll=None,
        during_task=False,
    ):
        self.during_task = during_task
        # A failed capture can still handle Help and retain spoken text.
        # Retain provisional prose if another transcript interrupts capture.
        # A scoped alias can still claim it once the origin is known.
        provisional = initial.state == "insert"
        if provisional:
            self.drafts.append(initial.command)
        if not provisional and self.may_need_model(initial):
            self.pending_speech = initial.transcript
        capture = {"op": "capture", "started": started}
        move = initial.scroll
        if move and move.pane is not None:
            capture["scroll"] = "named" if move.pane else "ordinary"
        elif self.decision and initial.state in ("insert", "boundary"):
            capture["scroll"] = "named"
        view = yield capture
        if initial.state == "refresh":
            if not (view.get("scope") or view.get("unreachable")):
                return "Refresh cancelled."
            receipt = yield {"op": "refresh"}
            return receipt.get("note", "Could not refresh this tab.")
        if view.get("unreachable") and initial.state not in (
            "next_tab",
            "previous_tab",
        ):
            self.save_pending()
            return "Iris cannot reach this tab."
        if self.debug.enabled and dialogue.allowed(self, initial.transcript, view):
            self.debug.write(
                "speech",
                request=self.request,
                heard=initial.transcript,
                route=initial.state,
            )
        self.turn = self.history.begin(initial.transcript, view)

        def failed(reason, *, uncertain=False, read_only=False, attempted=None):
            self.route = "model"
            self.pending_speech = None
            self.auto_pending = False
            return (
                yield from dialogue.run(
                    self,
                    initial.transcript,
                    view,
                    failure=reason,
                    attempted=attempted,
                    uncertain=uncertain,
                    read_only=read_only,
                    closing=initial.state in ("close", "hide"),
                )
            )

        def scroll(move, region_id=None):
            self.scroll_scope = view.get("scope")
            target = None
            if move.pane is not None:
                regions = view.get("regions", [])
                region = (
                    next((r for r in regions if str(r["id"]) == region_id), None)
                    if region_id is not None
                    else scroll_target(move.pane, regions)
                )
                if region is None:
                    self.scrolling = None
                    return (yield from failed("Scroll pane unavailable."))
                target = region["id"]
            result = yield {
                "op": "scroll",
                "target": target,
                "direction": move.direction,
                "size": move.size,
            }
            self.history.record(
                self.turn,
                "scroll",
                move.direction,
                status="completed" if result else "failed",
                effect=(
                    f"Pane bounds {result['bounds']}, scrollTop {result['scrollTop']}, moved {result.get('dy', 0)} pixels"
                    if "bounds" in result
                    else ""
                ),
            )
            if not result:
                self.scrolling = None
                return (
                    yield from failed(
                        "The previously selected pane is unavailable. The requested continuation "
                        "moved it by 0 pixels. No other pane was selected."
                        if target is None
                        else "Scroll pane unavailable."
                    )
                )
            self.scroll_bounds = result.get("bounds")
            return result["note"]

        unresolved = (
            move
            and move.pane
            and self.decision
            and scroll_target(move.pane, view.get("regions", [])) is None
            and dialogue.allowed(self, initial.transcript, view)
        )
        if move and not unresolved:
            return (yield from scroll(move))
        if provisional:
            self.drafts.pop()
        scope = view.get("scope")
        local = recognize(initial.transcript, self.store.corrections)
        model_first = self.decision is not None and dialogue.allowed(
            self, initial.transcript, view
        )
        intent = route(
            initial.transcript,
            awake,
            lambda phrase: self.store.alias(view.get("scope", ""), phrase),
            local=local,
            model_first=model_first,
        )
        self.pending_speech = None
        op, arg = intent.state, intent.command
        _, wake, phrase = local
        if phrase == "remember that":
            # This exact command requests learning even in a focused editor.
            # It has no dictation fallback. “Dictate remember that” still types.
            self.route = "model"
            return (
                yield from dialogue.run(self, intent.transcript, view, learning=True)
            )
        if op == "learn" or unresolved:
            op = "boundary"
        elif (
            scope
            and op in ("insert", "boundary", "switch")
            and not phrase.startswith("dictate ")
        ):
            # Preserve filename punctuation and case in argument values. Only
            # discard recogniser sentence punctuation and the recognised prefix.
            spoken = initial.transcript.strip().rstrip(".?!")
            if wake:
                spoken = re.sub(
                    r"^\W*(?:hey\W+)?[\w’']+[,.:!?\s]*", "", spoken, count=1, flags=re.I
                )
            bound = self.commands.resolve(scope, spoken)
            variant = False
            if (
                not model_first
                and not bound
                and op != "switch"
                and self.match_threshold < 1
            ):
                # Fuzzy wording cannot supply an explicit Send or clear request.
                fixed = BUILTINS | STANDALONE
                names = {
                    k
                    for k, v in fixed.items()
                    if v not in ("send", "clear_field", "stopped")
                }
                learned = {item["name"] for item in self.commands.list_commands(scope)}
                winner = match_command(
                    spoken, names | learned, threshold=self.match_threshold
                )
                if winner:
                    name, arguments = winner
                    if name in learned:
                        bound = self.commands.bind(scope, name, arguments)
                        variant = True
                    else:
                        op, arg = fixed[name], ""
            if bound:
                if view.get("private") or not haiku.safe(bound):
                    return "Learning unavailable here."
                receipt = yield from self.play(bound["steps"], variant=variant)
                if receipt["status"] == "completed":
                    return ""
                return (
                    yield from dialogue.run(
                        self, initial.transcript, view, recovery={**bound, **receipt}
                    )
                )
        if op == "boundary" and model_first and self.boundary is None:
            if not self.store.clean_prose(intent.transcript):
                return ""
            self.pending_speech = intent.transcript
            self.route = "model"
            mode = None
            if previous_scroll and self.scroll_scope == scope:
                mode = {
                    "direction": previous_scroll.direction,
                    "distance_in_panes": previous_scroll.size,
                    "selected_bounds": self.scroll_bounds,
                }
            outcome = yield from dialogue.run(
                self, intent.transcript, view, shortcuts=True, scroll_mode=mode
            )
            if self.reply_utterance:
                utterance = self.reply_utterance
            self.pending_speech = None
            if outcome is None:
                op, arg = "insert", intent.transcript
            elif isinstance(outcome, Result):
                op, arg = outcome.state, outcome.command
                self.history.record(self.turn, "shortcut", op, status="chosen")
                # The original task has already ended by the time a queued
                # utterance reaches Jev. It must not erase a dictation instead.
                if during_task and op in ("cancel", "clear_field"):
                    return "Task already ended."
                if op in ("stopped", "standby"):
                    self.interrupt_queue()
                    self.awake = op != "standby"
                    self.scrolling = None
                    return op, ""
                if op == "ignore":
                    self.scrolling = previous_scroll
                    return ""
                if op == "scroll":
                    move = outcome.scroll
                    last = move if move.direction else previous_scroll or Scroll()
                    self.scrolling = Scroll(None, last.direction, last.size)
                    return (yield from scroll(move, arg if arg.isdigit() else None))
                intent = outcome
            else:
                return outcome
        if op == "help":
            return "help", arg
        if op == "clarify":
            answer = yield {
                "op": "reply",
                "question": "Focus the main editor in this tab? Say Yes or Cancel.",
            }
            if answer != "yes":
                return "Cancelled"
            op = "main"
        if op == "hold":
            return (yield from failed("No send pending."))
        if op == "recover":
            if not self.drafts:
                return (yield from failed("No saved draft."))
            op, arg = "insert", self.drafts[-1]
        if op in (
            "destination",
            "switch",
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
            if op in ("destination", "switch"):
                rows = [r for r in rows if r["field"]]
                if op == "switch":
                    # A partial field name can describe a different navigation target.
                    rows = [r for r in rows if normalize(r["name"]) == arg]
                op = "focus"
            compatible = [r for r in rows if op in r["ops"]]
            # A pane toggle can share its name with the writing destination.
            if intent.state == "focus" and any(
                r["field"] and normalize(r["name"]) == arg for r in compatible
            ):
                compatible = [r for r in compatible if "toggle" not in r["ops"]]
            if model_first and op != "main":
                exact = {r["id"]: r for r in compatible if normalize(r["name"]) == arg}
                row = next(iter(exact.values())) if len(exact) == 1 else None
            else:
                row = match(arg, compatible, ambiguous=False)
            if op == "click" and row:
                # A longer label quoting the whole command may just be discussing it.
                label = normalize(row["name"])
                command = f"click {arg}"
                if label != command and f" {command} " in f" {label} ":
                    row = None
            if not row:
                op = "boundary"
            else:
                arg = row["id"]
        # Decide before any typing. A missing capture is not proof of no editor.
        if (
            op == "insert"
            and intent.state != "recover"
            and view.get("editing") is False
            and dialogue.allowed(self, intent.transcript, view)
        ):
            if phrase.startswith("dictate "):
                return (yield from dialogue.choose_editor(self, arg, view))
            if not self.store.clean_prose(intent.transcript):
                return ""
            self.pending_speech = intent.transcript
            self.route = "model"
            return (yield from dialogue.run(self, intent.transcript, view))
        if op == "boundary":
            if model_first and not self.store.clean_prose(intent.transcript):
                return ""
            if self.boundary is None:
                self.pending_speech = intent.transcript
                if intent.state in ("main", "clarify"):
                    # Keep the ambiguous editor protected if clarification fails.
                    yield {"op": "main"}
                self.route = "model"
                outcome = yield from dialogue.run(
                    self,
                    intent.transcript,
                    view,
                    closing=intent.state in ("close", "hide"),
                )
                if self.reply_utterance:
                    utterance = self.reply_utterance
                if outcome is not None:
                    return outcome
            elif self.boundary(intent.transcript) != "dictate":
                if intent.state in ("main", "clarify"):
                    # Keep subsequent dictation out of an unresolved editor.
                    result = yield {"op": "main"}
                    return result.get("note", "Choose an editor before dictating.")
                if intent.state in ("destination", "switch", "focus"):
                    return "No unique focus destination. Try a more specific name."
                return "Unresolved command. Try a more specific name."
            self.pending_speech = None
            op, arg = "insert", intent.transcript
        if op == "insert":
            # Only clean ordinary prose after command and lesson resolution.
            if (
                intent.state == "insert" or (model_first and intent.state == "boundary")
            ) and arg == intent.transcript:
                arg = self.store.clean_prose(arg)
                if not arg:
                    return ""
            if intent.state != "recover":
                self.drafts.append(arg)
            receipt = yield {
                "op": "insert",
                "text": arg,
                "dictated": intent.state != "recover",
            }
            self.history.record(
                self.turn,
                "insert",
                status="inserted" if receipt.get("inserted") else "unverified",
            )
            if not receipt.get("inserted"):
                if not dialogue.allowed(self, initial.transcript, view):
                    return "Insertion unverified. Draft saved locally."
                return (
                    yield from failed(
                        "The user asked for these words to be typed, not carried out. Iris could not confirm they were typed, and has saved a copy."
                        if phrase.startswith("dictate ")
                        else "Insertion unverified. Draft saved locally.",
                        uncertain=True,
                    )
                )
            self.drafts.pop()
            if (
                intent.state == "recover"
                or self.queue
                or self.utterance != utterance
                or not self.store.auto_send
            ):
                return "Inserted"
            if not self.keyboard:
                self.history.record(
                    self.turn, "auto", status="failed", effect="Keyboard unavailable"
                )
                return "Inserted. Automatic send unavailable."
            self.close_question()
            self.auto_pending = True
            yield {"op": "countdown"}
            op = "auto"
        if op in ("undo", "redo", "send", "auto", "key"):
            key = {
                "undo": "Ctrl+Z",
                "redo": "Ctrl+Shift+Z",
                "send": "Enter",
                "auto": "Enter",
            }.get(op, arg)
            if not self.keyboard:
                self.history.record(
                    self.turn, op, key, status="failed", effect="Keyboard unavailable"
                )
                return "Keyboard unavailable. No key pressed."
            action = {
                "op": "key",
                "key": key,
                "mode": op,
                "review": op not in ("send", "auto") and risky_key(key),
            }
        else:
            action = {"op": op, "target": arg}
        # Local control IDs expire after a redraw. Retain only the spoken target.
        target = next(
            (
                {"role": r["role"], "label": r["label"]}
                for r in view.get("rows", [])
                if r["id"] == action.get("target")
            ),
            None,
        )
        result = yield action
        confirmed = bool(result.get("confirm"))
        if confirmed:
            question = "Review the highlighted action. Say Yes or Cancel."
            if op == "clear_field":
                question = "Clear the entire highlighted field? Say Yes or Cancel."
            if op == "main":
                question = (
                    f"Focus the highlighted editor ({result['position']} of {result['count']} in page order)? "
                    "Say Yes or Cancel."
                )
            answer = yield {"op": "reply", "question": question}
            if answer != "yes":
                self.history.record(self.turn, op, target=target, status="cancelled")
                return "Cancelled"
            result = yield dict(**action, confirmed=True)
        if action["op"] == "key" and not result.get("expires"):
            note = result.get("note") or "Key not pressed. Target unavailable."
            self.history.record(self.turn, op, key, status="failed", effect=note)
            return note
        self.history.record(
            self.turn,
            op,
            action.get("key", ""),
            target=result.get("step") or target,
            status=result.get("status", "attempted"),
        )
        if result.get("expires") and action["op"] == "key":
            try:
                status = self.keyboard.press(
                    {"key": key, "expires": result["expires"], "confirmed": confirmed}
                )
            except OSError:
                status = "unknown"
            if status != "pressed":
                return "Key delivery unverified."
            return ""
        # Cancel is limited to the last unchanged dictation. There is no
        # alternative action to find when that span is gone.
        if op == "cancel" and result.get("status") == "no_effect":
            return result["note"]
        if result.get("status") in ("no_effect", "uncertain") or not result.get("note"):
            return (
                yield from failed(
                    result.get("note", f"{op} unavailable or target changed."),
                    uncertain=result.get("status") == "uncertain"
                    or (not result and action["op"] not in ("key", "focus", "main")),
                    attempted=target
                    if not result
                    and op in ("click", "select", "toggle", "hide", "close")
                    else None,
                    read_only=op in ("auto", "send"),
                )
            )
        return result["note"]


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


def main(recorder=RECORDER, keyboard_factory=Keyboard, transport=haiku.post):
    with (ROOT / "listener.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            keyboard = keyboard_factory()
        except (ImportError, OSError):
            keyboard = None
        session = Session(Store(ROOT / "iris.sqlite3"), keyboard, transport=transport)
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
                    session.sustained,
                )
            finally:
                proc.terminate()


if __name__ == "__main__":
    main()
