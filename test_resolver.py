"""Offline checks of the single-call wording resolver."""

import unittest
from unittest.mock import patch

import haiku
from haiku import resolve


class ResolverTest(unittest.TestCase):
    def setUp(self):
        model = patch("haiku.interpret", autospec=True)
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
                self.assertEqual(resolve(phrase, available, rows={}), ["command", command, ""])
                self.model.assert_called_once_with(
                    {}, [{"request": phrase, "commands": choices}],
                    prompt=haiku.PAGE_PROMPT + haiku.COMMAND_PROMPT, report=False,
                    application=None, image=None,
                )

    def test_direct_or_empty_stays_local(self):
        self.assertIsNone(resolve("scroll up", ["scroll up"]))
        self.assertIsNone(resolve("display files", []))
        self.model.assert_not_called()

    def test_page_replies_go_to_normal_validation_without_a_binding(self):
        for reply in (
            ["clarify", "", "Which one?"], ["answer", "", "blue"],
            ["point", "100,200", ""], ["open", "1", ""],
        ):
            with self.subTest(reply=reply):
                self.model.reset_mock()
                self.model.return_value = [reply]
                self.assertEqual(resolve("show me that", ["open notes"], rows={}), reply)
                self.model.assert_called_once()

    def test_invalid_command_selection(self):
        for key, extra in (("c1", "open files"), ("open files", ""), ("c2", ""), ("1", "")):
            with self.subTest(key=key):
                self.model.reset_mock()
                self.model.return_value = [["command", key, extra]]
                with self.assertRaises(haiku.HaikuError):
                    resolve("show me that", ["open notes"])
                self.model.assert_called_once()

    def test_outage_is_reportable_without_retry(self):
        self.model.side_effect = haiku.HaikuError("offline")
        with self.assertRaisesRegex(haiku.HaikuError, "offline"):
            resolve("page upwards", ["scroll up"])
        self.model.assert_called_once()
