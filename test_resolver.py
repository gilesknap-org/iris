"""Offline checks of the single-call wording resolver."""

import unittest
from unittest.mock import patch

import haiku
import resolver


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
                rows = {str(i): name for i, name in enumerate(available, 1)}
                key = str(available.index(command) + 1)
                self.model.return_value = [["command", key, ""]]
                self.assertEqual(resolver.resolve(phrase, available), command)
                self.model.assert_called_once_with(rows, [phrase], prompt=resolver.PROMPT, report=False)

    def test_direct_or_empty_stays_local(self):
        self.assertIsNone(resolver.resolve("scroll up", ["scroll up"]))
        self.assertIsNone(resolver.resolve("display files", []))
        self.model.assert_not_called()

    def test_decline_or_invalid_selection_never_becomes_a_command(self):
        for reply in (
            ["clarify", "", ""], ["answer", "", "blue"], ["dictate", "", ""],
            ["point", "1", ""], ["command", "1", "open files"],
            ["command", "open files", ""], ["command", "2", ""],
        ):
            with self.subTest(reply=reply):
                self.model.reset_mock()
                self.model.return_value = [reply]
                self.assertIsNone(resolver.resolve("show me that", ["open notes"]))
                self.model.assert_called_once()

    def test_outage_is_reportable_without_retry(self):
        self.model.side_effect = haiku.HaikuError("offline")
        with self.assertRaisesRegex(haiku.HaikuError, "offline"):
            resolver.resolve("page upwards", ["scroll up"])
        self.model.assert_called_once()
