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
from history import History
from routing import (
    Result,
    Scroll,
    match,
    normalize,
    recognize,
    route,
    scroll_command,
    scroll_followup,
    scroll_target,
)
from store import Store, binding, number_argument, number_prefix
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
    "No send pending.",
    "Dictation removed.",
    "Field cleared.",
    "Navigation requested",
    "Click issued. Check the result.",
    "Already at the limit.",
    "Field already empty.",
}
TOASTS = {
    "No steps saved. Try learning again.": "No steps saved.",
    "Page changed. Nothing saved.": "Page changed. Nothing saved.",
    "Learning unavailable here.": "I can’t learn here.",
    "Choose a phrase outside built-in commands.": "Choose a different phrase.",
    "Demonstrate a result to select.": "Show which result to select.",
    "No saved draft.": "No saved draft.",
    "No unchanged dictation here.": "No dictation to remove.",
    "No learned correction available.": "No saved correction.",
    "Focus an editable field.": "Choose an editor.",
    "Choose an editor first.": "Choose an editor.",
    "No unique main editor. Choose an editor before dictating.": "Choose an editor.",
    "Try the pane’s heading or position.": "Pane not found.",
    "No safe dismissal available.": "I can’t close that.",
    "Learned control unavailable. Try again.": "I couldn’t find that.",
    "Private or sensitive request. Kept local.": "Kept private.",
    "Sensitive reply withheld locally.": "Reply kept private.",
    "Target changed or unavailable. Check the page.": "Target unavailable.",
    "Timed out. Check the page before retrying.": "Request timed out.",
    "Insertion unverified. Check the editor, then say Recover draft.": "Check your draft.",
    "Removal unverified. Check the field.": "Check your draft.",
    "Key not verified. Check the page.": "Check before repeating.",
    "Key delivery uncertain.": "Check before repeating.",
    "Inserted. Keyboard unavailable.": "Keyboard unavailable.",
    "Keyboard unavailable. Draft retained.": "Keyboard unavailable.",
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
        self.history = History(store.disabled, haiku.safe)
        # Wait for the extension's saved preference before retaining any speech.
        self.history.resize(0)
        self.turn = None
        self.scrolling = None
        self.scroll_scope = None
        self.guide = None
        self.guide_closed = 0
        self.command_edit = self.command_input = None
        self.learning = None
        # A clarified command, held only until the next utterance.
        self.offer = self.accepting = None
        self.offered = 0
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
        self.request_start = None
        self.model_calls = 0
        self.utterance = 0
        self.answer_step = self.reply_utterance = None
        self.auto_pending = False
        self.task = self.waiting = self.timer = None
        self.drafts = []
        self.paused = False

    def status(self, state="listening", note="", *, scroll=0):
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
                self.store.record(
                    dict(
                        time=datetime.now(UTC).isoformat(),
                        build=BUILD,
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
                else "",
                "trace": list(self.trace),
                "paused": self.paused,
                "lesson": self.learning and self.learning[0],
                "offer": self.offer and self.offer[:2],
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

    def end_lesson(self):
        self.learning = None
        self.guide_closed = time.time_ns() // 1000000

    def propose(self, scope, phrase, steps):
        # Learned commands never replace built-in ones.
        if haiku.safe(steps) and route("iris " + phrase, True).state == "boundary":
            self.offer = scope, phrase, steps
            self.offered = time.time_ns() // 1000000

    def interrupt(self):
        self.offer = None
        if self.learning:
            self.end_lesson()
        self.save_pending()
        self.interrupt_queue()
        self.reset()

    def interrupt_queue(self):
        for intent, *_ in self.queue:
            if intent.state == "insert" or intent.prose or self.may_need_model(intent):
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
        self.turn = None
        self.paused = False
        self.auto_pending = False
        self.request += 1
        emit({"reset": self.request})

    def show_commands(self, action):
        scope = action["commandsFor"]
        document = action["document"]

        def visible():
            return [row for row in self.store.commands(scope) if haiku.safe(row[0])]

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
                        note = self.store.edit_command(scope, pending[2], pending[4])
                    except sqlite3.Error:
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
            reply = "save"
            prompt = f"“{old}{suffix}” → “{name}{suffix}”. Say Save or Cancel."
        else:
            return "Try “Rename one to …” with a new phrase."
        self.command_edit = scope, document, row, reply, name
        return prompt

    def control(self, action):
        with self.lock:
            if isinstance(action, dict):
                if "historyLength" in action:
                    self.history.resize(action["historyLength"])
                elif "pageLeft" in action:
                    self.scrolling = None
                    if self.offer:
                        self.offer = None
                        self.status()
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
            local = recognize(transcript, self.store.corrections)
            words, wake, command = local
            fresh = bool(wake) or words.startswith("dictate ")
            intent = None
            if self.scrolling and not fresh and command != "stop":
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
                if command in ("cancel", "cancel all") or (
                    command == "back" and not self.guide
                ):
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
                    if command == "back":
                        self.guide = ""
                    elif intent.state == "help":
                        self.guide = intent.command
                    elif (topic := route("help " + command, True)).state == "help":
                        self.guide = topic.command
                    self.status("help", self.guide)
                return
            # Speech that began before the offer appeared cannot answer it.
            accepting = None
            if command == "remember that" and self.started > self.offered:
                accepting = self.offer
            # A short miss must not reach dictation or the model. The current
            # page may still recognise it as an alias or a learned command.
            if (
                self.scrolling
                and not fresh
                and intent.state in ("insert", "boundary")
                and len(words.split()) <= 3
                and not self.store.alias(self.scroll_scope, command)
                and self.store.steps(self.scroll_scope, command) is None
            ):
                return
            if not intent.scroll:
                self.scrolling = None
            was_awake = self.awake
            self.awake = intent.state != "standby"
            if self.learning and intent.state == "listening":
                return  # The wake word may arrive separately from Done or Save.
            if intent.state in ("standby", "stopped", "listening"):
                self.interrupt()
                self.status(intent.state)
                return
            if self.learning:
                if command in ("cancel", "cancel all"):
                    self.interrupt()
                    self.status(note="Cancelled")
                elif self.waiting == "reply" and self.answer_step == self.step:
                    if command in (
                        "save",
                        "yes",
                        "save as fixed",
                        "retry",
                        "retry teaching",
                    ):
                        self.advance(command)
                elif command == "done" and not self.task:
                    self.reset()
                    self.start(
                        (Result("done", transcript), True, self.started, self.utterance)
                    )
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
                if (scroll := scroll_command(answer)) and scroll.direction:
                    emit({"dialogScroll": scroll.direction, "request": self.request})
                elif answer in ("wait", "hold on", "resume"):
                    self.paused = answer != "resume"
                    self.status(
                        "question",
                        "Paused. Say Resume." if self.paused else self.question,
                    )
                elif answer in ("cancel", "cancel all", "back", "escape") or (
                    not self.natural and answer == "no"
                ):
                    if answer == "cancel all":
                        self.interrupt()
                    else:
                        self.reset()
                    self.status(note="Cancelled")
                    self.drain()
                elif not self.paused:
                    self.reply_utterance = self.utterance
                    self.advance(transcript if self.natural else answer)
                return
            # A wake-prefixed cancellation or speech during a model call
            # belongs to the active task, never to a subsequent editor.
            if intent.state in ("cancel", "clear_field") and (
                self.task or self.busy_at_onset or self.answer_step is not None
            ):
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
            entry = (intent, was_awake, self.started, self.utterance)
            if self.task and not fresh:
                self.queue.append(entry)
                return
            if fresh:
                self.interrupt()
            else:
                self.reset()
            self.start(entry, accepting)

    def start(self, entry, accepting=None):
        self.offer, self.accepting = None, accepting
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
        if self.learning:
            self.queue.clear()
        elif self.guide is not None:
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
            if self.learning and self.waiting == "network":
                self.advance(("unavailable", {}))
            elif self.waiting == "countdown":
                self.advance(None)
            else:
                if self.learning:
                    self.end_lesson()
                self.reset()
                self.status(note="Timed out. Check the page before retrying.")
                self.drain()

    def advance(self, value):
        if self.waiting == "reply":
            # Keep the reply window through follow-up processing. Speech
            # split by a pause must not drain into the editor as a new turn.
            self.status("processing")
        if self.timer:
            self.timer.cancel()
        try:
            if isinstance(value, haiku.Failure):
                raise value
            action = self.task.send(value)
        except (
            haiku.Failure,
            KeyError,
            TypeError,
            ValueError,
            OSError,
            OverflowError,
        ) as exc:
            if self.learning:
                self.end_lesson()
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
            self.question = action["question"]
            self.status("question", self.question)
        elif self.waiting == "network":
            self.model_calls += 1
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
            self.waiting = "browser"
            emit(dict(request=self.request, step=self.step, **action))
        self.timer = threading.Timer(
            2 if self.waiting == "countdown" else 30, self.timeout, [self.step]
        )
        self.timer.daemon = True
        self.timer.start()

    def replay(self, steps, variant=False):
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
                if answer not in ("yes", "ok", "okay"):
                    return "Cancelled"
                result = yield {**action, "confirmed": True}
            if result.get("next", 0) <= start:
                return "Learned control unavailable. Try again."
            start = result["next"]
        return ""

    def finish_lesson(self, view, scope):
        lesson, origin, phrase = self.learning
        result = yield {"op": "finish", "lesson": lesson}
        steps = result.get("steps")
        if not steps or not haiku.safe(steps) or scope != origin or view.get("private"):
            self.end_lesson()
            return "No steps saved. Try learning again."
        proposal = {}
        name = "local"
        if not self.store.disabled(origin) and (yield {"op": "cloudCheck"}).get("ok"):
            name, proposal = yield {
                "op": "network",
                "conversation": haiku.Lesson(phrase, steps, self.transport),
                "result": None,
            }
        prefix = binding(phrase, steps, proposal)
        if not any(s["role"] != "searchbox" for s in steps):
            self.end_lesson()
            return "Demonstrate a result to select."
        interpretation = "Fixed command: " + phrase
        if prefix:
            argument = phrase[len(prefix) + 1 :]
            digits = number_argument(argument)
            labels = []
            for i, (step, part) in enumerate(zip(steps, proposal["values"])):
                label = step["label"]
                if step["role"] == "searchbox" and any(proposal["values"][i + 1 :]):
                    step["query"] = argument
                    label = "Search [value]"
                elif part:
                    start = number_prefix(label, part, digits)
                    if start is not None:
                        label = start + "[number] (title may vary)"
                    else:
                        label = label.replace(part, "[value]")
                labels.append(label)
            interpretation = prefix + " [value] → " + " → ".join(labels)
        elif name != "fixed":
            interpretation = "Local fallback · " + interpretation
        shown = yield {"op": "interpret", "lesson": lesson, "text": interpretation}
        if not shown.get("ok"):
            self.end_lesson()
            return "Page changed. Nothing saved."
        answer = yield {
            "op": "reply",
            "question": "Say Save, Save as fixed, Retry or Cancel.",
        }
        if answer.startswith("retry"):
            result = yield {"op": "learn", "lesson": lesson, "phrase": phrase}
            if result.get("ok"):
                return ""
            self.end_lesson()
            return "Learning unavailable here."
        self.end_lesson()
        if answer == "save as fixed":
            prefix = None
        if prefix:
            for step, part in zip(steps, proposal["values"]):
                if part:
                    step["variable"] = part
                    if (
                        start := number_prefix(step["label"], part, digits)
                    ) is not None:
                        step["numberPrefix"] = start
        steps = [
            s for s in steps if s["role"] != "searchbox" or (prefix and s.get("query"))
        ]
        self.store.learn(origin, phrase, steps, prefix)
        return "Command saved"

    def execute(self, initial, awake, started, utterance):
        # A failed capture can still handle Help and retain spoken text.
        # Retain provisional prose if another transcript interrupts capture.
        # A scoped alias can still claim it once the origin is known.
        provisional = initial.state == "insert" or initial.prose
        if provisional:
            self.drafts.append(initial.transcript if initial.prose else initial.command)
        if not provisional and self.may_need_model(initial):
            self.pending_speech = initial.transcript
        capture = {"op": "capture", "started": started}
        move = initial.scroll
        if move and move.pane is not None:
            capture["scroll"] = "named" if move.pane else "ordinary"
        view = yield capture
        self.turn = self.history.begin(initial.transcript, view)
        if move:
            self.scroll_scope = view.get("scope")
            target = None
            if move.pane is not None:
                region = scroll_target(move.pane, view.get("regions", []))
                if region is None:
                    self.scrolling = None
                    return "Try the pane’s heading or position."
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
                status=result.get("status", "attempted"),
            )
            if not result:
                self.scrolling = None
                return "Try the pane’s heading or position."
            return result["note"]
        if provisional:
            self.drafts.pop()
        scope = view.get("scope")
        if initial.state == "done":
            return (yield from self.finish_lesson(view, scope))
        if initial.state == "learn":
            phrase = initial.command
            if not scope or view.get("private") or not haiku.safe(initial.transcript):
                return "Learning unavailable here."
            trial = "iris " + phrase
            local = recognize(trial, self.store.corrections)
            if route(trial, True, local=local).state != "boundary":
                return "Choose a phrase outside built-in commands."
            self.learning = (self.request, scope, phrase)
            result = yield {"op": "learn", "lesson": self.request, "phrase": phrase}
            if not result.get("ok"):
                self.end_lesson()
                return "Learning unavailable here."
            return ""
        local = recognize(initial.transcript, self.store.corrections)
        intent = route(
            initial.transcript,
            awake,
            lambda phrase: self.store.alias(view.get("scope", ""), phrase),
            local=local,
        )
        self.pending_speech = None
        # The page may have changed since. Elsewhere these are ordinary words.
        if self.accepting and self.accepting[0] == scope and not view.get("private"):
            self.store.learn(*self.accepting)
            return "Command saved"
        op, arg = intent.state, intent.command
        if scope and op in ("boundary", "insert"):
            _, wake, phrase = local
            if not phrase.startswith("dictate "):
                steps = self.store.steps(scope, phrase)
                variant = steps is None and bool(wake) and op == "boundary"
                if variant:
                    steps = self.store.navigation_variant(scope, phrase)
                if steps == []:
                    return "Learned control unavailable. Try again."
                if steps:
                    if view.get("private") or not haiku.safe(steps):
                        return "Learning unavailable here."
                    return (yield from self.replay(steps, variant))
        if op == "help":
            return "help", arg
        if op == "clarify":
            answer = yield {
                "op": "reply",
                "question": "Focus the main editor in this tab? Say Yes or Cancel.",
            }
            if answer not in ("yes", "ok", "okay"):
                return "Cancelled"
            op = "main"
        if op == "hold":
            return "No send pending."
        if op == "correction":
            return "No learned correction available."
        if op == "recover":
            if not self.drafts:
                return "No saved draft."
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
            row = match(arg, compatible, ambiguous=False)
            if op == "click" and row:
                # A longer label quoting the whole command may just be discussing it.
                label = normalize(row["name"])
                command = f"click {arg}"
                if label != command and f" {command} " in f" {label} ":
                    row = None
            if row is None and intent.prose:
                op, arg = "insert", intent.transcript
            elif not row:
                op = "boundary"
            else:
                arg = row["id"]
        # Decide before any typing. A missing capture is not proof of no editor.
        if (
            op == "insert"
            and intent.state != "recover"
            and view.get("editing") is False
            and local[2].partition(" ")[0] != "dictate"
            and dialogue.allowed(self, intent.transcript, view)
        ):
            if not self.store.clean_prose(intent.transcript):
                return ""
            self.pending_speech = intent.transcript
            self.route = "model"
            return (
                yield from dialogue.run(self, intent.transcript, view, unfocused=True)
            )
        if op == "boundary":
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
            if intent.state == "insert" and arg == intent.transcript:
                arg = self.store.clean_prose(arg)
                if not arg:
                    return ""
            if intent.state != "recover":
                self.drafts.append(arg)
            receipt = yield {"op": "insert", "text": arg}
            self.history.record(
                self.turn,
                "insert",
                status="inserted" if receipt.get("inserted") else "unverified",
            )
            if not receipt.get("inserted"):
                return "Insertion unverified. Check the editor, then say Recover draft."
            self.drafts.pop()
            if (
                intent.state == "recover"
                or self.queue
                or self.utterance != utterance
                or not self.store.auto_send
            ):
                return "Inserted"
            if not self.keyboard:
                return "Inserted. Keyboard unavailable."
            self.close_question()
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
                {"label": r["name"]}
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
            if answer not in ("yes", "ok", "okay"):
                self.history.record(self.turn, op, target=target, status="cancelled")
                return "Cancelled"
            result = yield dict(**action, confirmed=True)
        self.history.record(
            self.turn,
            op,
            action.get("key", ""),
            target=target,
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
                return "Key not verified. Check the page."
            return ""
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
                )
            finally:
                proc.terminate()


if __name__ == "__main__":
    main()
