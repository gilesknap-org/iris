"""Offline checks of the single-call wording resolver."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import haiku
import resolver
import vocabulary


class ResolverTest(unittest.TestCase):
    def setUp(self):
        model = patch("resolver.haiku.interpret", autospec=True)
        self.model = model.start()
        self.addCleanup(model.stop)

    def test_one_request_with_actual_words_and_only_available_commands(self):
        controls = ["next tab", "previous tab", "scroll up", "scroll down"]
        for phrase, command, destinations in (
            ("scroll up page", "scroll up", []),
            ("advance a page length", "scroll down", []),
            ("move me one tab backwards", "previous tab", []),
            ("onto the next browser tab please", "next tab", []),
            ("display files", "open files", ["open files", "open notes"]),
            ("take me to files", "open the files", ["open notes", "open the files"]),
            ("bring the forecast into view", "show forecast", ["show forecast", "show radar"]),
            ("let me have a look at the reading room", "switch to reading room",
             ["switch to reading room", "open catalogue"]),
        ):
            with self.subTest(phrase=phrase):
                self.model.reset_mock()
                available = controls + destinations
                choices = {f"c{i}": name for i, name in enumerate(available, 1)}
                key = f"c{available.index(command) + 1}"
                self.model.return_value = [["command", key, ""]]
                self.assertEqual(resolver.resolve(phrase, available), ["command", command, ""])
                self.model.assert_called_once_with(
                    None, [{"request": phrase, "commands": choices}],
                    prompt=haiku.PAGE_PROMPT + resolver.PROMPT, report=False,
                    application=None, image=None,
                )

    def test_direct_or_empty_stays_local(self):
        self.assertIsNone(resolver.resolve("scroll up", ["scroll up"]))
        self.assertIsNone(resolver.resolve("display files", []))
        self.model.assert_not_called()

    def test_page_replies_go_to_normal_validation_without_a_binding(self):
        for reply in (
            ["clarify", "", "Which one?"], ["answer", "", "blue"],
            ["point", "100,200", ""], ["open", "1", ""],
        ):
            with self.subTest(reply=reply):
                self.model.reset_mock()
                self.model.return_value = [reply]
                self.assertEqual(resolver.resolve("show me that", ["open notes"], rows={}), reply)
                self.model.assert_called_once()

    def test_invalid_command_selection(self):
        for key, extra in (("c1", "open files"), ("open files", ""), ("c2", ""), ("1", "")):
            with self.subTest(key=key):
                self.model.reset_mock()
                self.model.return_value = [["command", key, extra]]
                with self.assertRaises(haiku.HaikuError):
                    resolver.resolve("show me that", ["open notes"])
                self.model.assert_called_once()

    def test_current_status_moves_but_relative_operation_replays(self):
        scope = {"origin": "https://inbox.test", "application": "Inbox"}
        phrase = "switch to the currently snoozed thread"
        commands = ["next tab", "open alpha", "open beta"]

        def interpret(rows, requests, **kwargs):
            request, = requests
            if request["request"] == phrase:
                key, = [key for key, row in rows.items() if row["state"] == "snoozed"]
                return [["open", key, ""]]
            self.assertEqual(request["request"], "tab forward")
            return [["command", "c1", ""]]

        self.model.side_effect = interpret
        with TemporaryDirectory() as folder, patch.object(
            vocabulary, "PERSONAL", Path(folder) / "navigation.db"
        ):
            path = Path(folder) / "vocabulary.db"
            builtins = {"next tab": "tab.next"}
            store = vocabulary.Vocabulary(path, builtins)
            def dispatch(words, rows):
                if match := store.resolve(words, **scope):
                    return ["command", match.command, ""]
                reply = resolver.resolve(words, commands, rows=rows)
                # Simulate the executor succeeding for either kind of reply.
                if reply[0] == "command":
                    store.learn(words, reply[1], **scope)
                return reply

            for snoozed in ("A", "B"):
                rows = {
                    key: {"label": label, "navigable": True,
                          "state": "snoozed" if key == snoozed else "active"}
                    for key, label in (("A", "Alpha"), ("B", "Beta"))
                }
                reply = dispatch(phrase, rows)
                self.assertEqual(reply, ["open", snoozed, ""])
                self.assertIsNone(store.resolve(phrase, **scope))
            self.assertEqual(self.model.call_count, 2)
            reply = dispatch("tab forward", rows)
            self.assertEqual(reply, ["command", "next tab", ""])
            store = vocabulary.Vocabulary(path, builtins, read_only=True)
            self.assertEqual(dispatch("tab forward", {}), ["command", "next tab", ""])
            self.assertIsNone(store.resolve(phrase, **scope))
            self.assertEqual(self.model.call_count, 3)

    def test_outage_is_reportable_without_retry(self):
        self.model.side_effect = haiku.HaikuError("offline")
        with self.assertRaisesRegex(haiku.HaikuError, "offline"):
            resolver.resolve("page upwards", ["scroll up"])
        self.model.assert_called_once()
