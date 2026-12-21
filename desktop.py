#!/usr/bin/python3
"""Opt-in local dictation for Linux accessibility editors."""

import argparse
import json
import re
import select
import struct
import subprocess
import time
from pathlib import Path

import gi

gi.require_version("Atspi", "2.0")
from gi.repository import Atspi, GLib

State = Atspi.StateType


def focused():
    context = GLib.MainContext.default()
    while context.pending():
        context.iteration(False)
    frames = [
        frame
        for app in Atspi.get_desktop(0)
        for frame in app
        if frame and frame.get_state_set().contains(State.ACTIVE)
    ]
    if len(frames) != 1:
        return None
    stack = frames[:]
    for _ in range(500):
        if not stack:
            break
        node = stack.pop()
        states = node.get_state_set()
        if states.contains(State.FOCUSED):
            if (
                node.get_role() in (Atspi.Role.TEXT, Atspi.Role.ENTRY)
                and states.contains(State.EDITABLE)
                and states.contains(State.SHOWING)
                and node.is_editable_text()
                and not re.search(
                    r"password|token|secret|pin\b|card|verification",
                    node.get_name(),
                    re.I,
                )
            ):
                return node
            break
        if node.get_child_count() <= 500:
            stack.extend(child for child in node if child)
    return None


def snapshot():
    node = focused()
    if node is None or node.get_n_selections() or node.get_character_count() > 50000:
        return None
    pos = node.get_caret_offset()
    text = Atspi.Text.get_text(node, 0, -1)
    if 0 <= pos <= len(text):
        return node, text, pos


class Dictation:
    def __init__(self, auto):
        self.auto = auto
        self.clear()

    def clear(self):
        self.deadline = self.draft = self.start = None

    def event(self, event):
        if event.get("speaking"):
            self.deadline = None
            self.start = snapshot()
            if self.start != self.draft:
                self.draft = None
            return
        start, self.start = self.start, None
        if event.get("draft") == "cancel all":
            print("Cancel all requires Iris Voice in Chrome", flush=True)
            return
        if not start or snapshot() != start:
            self.clear()
            return
        words = event.get("transcript", "").strip()
        command = (
            event.get("draft") if "unmatched" in event else words.lower().rstrip(".!?")
        )
        if not words or event.get("draft", command) in ("wait", "hold on", "cancel send"):
            return
        if command in ("send it", "cancel"):
            if self.draft:
                self.finish(command)
            return
        if event.get("command") == "help" or event.get("addressed") or event.get("check") or "awake" in event:
            self.clear()
            return
        node, text, pos = start
        if not self.draft:
            self.begin = pos
        if pos and not text[pos - 1].isspace() and words[0] not in ".,!?":
            words = " " + words
        expected = text[:pos] + words + text[pos:]
        end = pos + len(words)
        self.clear()
        if not node.insert_text(pos, words, len(words.encode())):
            return
        current = snapshot()
        if current == (node, expected, pos):
            node.set_caret_offset(end)
        if snapshot() == (node, expected, end):
            self.draft = node, expected, end
            if self.auto:
                self.deadline = time.monotonic() + 2

    def finish(self, command):
        draft = self.draft
        self.clear()
        if not draft or snapshot() != draft:
            return
        node, _, end = draft
        if command == "cancel":
            node.delete_text(self.begin, end)
        elif node.get_state_set().contains(State.MULTI_LINE):
            node.insert_text(end, "\n", 1)
        else:
            # Target the original widget. Global key injection can hit another app.
            for index in range(node.get_n_actions()):
                if node.get_action_name(index).lower() == "activate":
                    node.do_action(index)
                    return
            print("No field-specific Enter action available", flush=True)

    def tick(self):
        if self.draft and self.draft != snapshot():
            self.clear()
        if self.deadline and time.monotonic() >= self.deadline:
            if time.monotonic() - self.deadline < 1:
                self.finish("send it")
            else:
                self.clear()


def run(stream, auto):
    session = Dictation(auto)
    while True:
        try:
            if select.select([stream], [], [], 0.05 if session.draft else None)[0]:
                header = stream.read(4)
                if len(header) != 4:
                    return
                (size,) = struct.unpack("=I", header)
                session.event(json.loads(stream.read(size)))
            else:
                session.tick()
        except (GLib.Error, AttributeError, IndexError, TypeError):
            session.clear()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--auto-enter", action="store_true")
    args = parser.parse_args()
    with subprocess.Popen(
        [
            Path.home() / ".cache/iris/speech/bin/python",
            Path(__file__).with_name("speech.py"),
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        bufsize=0,
    ) as host:
        try:
            run(host.stdout, args.auto_enter)
        finally:
            host.stdin.close()
