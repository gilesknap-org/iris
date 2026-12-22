"""Offline tests for advisory wording. Run python3 -B -m unittest test_synonyms."""

import unittest
from unittest.mock import patch

import haiku
from synonyms import equivalent, suggest


class SynonymsTest(unittest.TestCase):
    def setUp(self):
        model = patch("synonyms.haiku.interpret", autospec=True)
        self.interpret = model.start()
        self.addCleanup(model.stop)

    def test_private_destination_and_stable_deduplication(self):
        self.interpret.return_value = [[
            " Show  <destination> ", "show <destination>", "go to <destination>",
        ]]
        for destination in ("the orchard map", "reading room"):
            with self.subTest(destination=destination):
                self.assertEqual(suggest("open " + destination),
                                 ["show " + destination, "go to " + destination])
                args, kwargs = self.interpret.call_args
                self.assertEqual(args, (None, ["open <destination>"]))
                self.assertEqual(set(kwargs), {"prompt", "report"})
                self.assertFalse(kwargs["report"])
                self.assertNotIn(destination, kwargs["prompt"])
        self.assertEqual(self.interpret.call_count, 2)

    def test_only_exact_templates(self):
        for idea in (
            "open <destination>", "show garden", "show catalog", "show",
            "show all <destination>", "show <destination> <destination>",
            "do not show <destination>", "delete <destination>",
            "show <destination> and approve", "show <destination> then send",
            "always show <destination>", "dictate show <destination>",
            "show links", "cancel", "next tab", "show <destination>!",
        ):
            with self.subTest(idea=idea):
                self.interpret.return_value = [[idea, "", "view <destination>"]]
                self.assertEqual(suggest("open catalog"), ["view catalog"])

    def test_fixed_direction_and_object(self):
        for command, valid, opposite, changed in (
            ("next tab", "tab forward", "tab back", "next window"),
            ("previous tab", "go to the previous tab", "next tab", "previous thread"),
            ("scroll up", "scroll the page up", "scroll down", "scroll to top"),
            ("scroll down", "scroll down the page", "scroll up", "scroll down twice"),
        ):
            with self.subTest(command=command):
                self.interpret.return_value = [[opposite, valid, changed]]
                self.assertEqual(suggest(command), [valid])
                self.assertTrue(equivalent(command, valid))
                self.assertFalse(equivalent(command, opposite))
                self.assertFalse(equivalent(command, changed))

    def test_unsupported_commands_stay_local(self):
        for command in (
            "show links", "open links", "open visible item list", "open a new browser tab", "show next tab",
            "open controls", "open buttons", "open panes", "open panels", "open the beginning",
            "open this", "open it", "open that", "open second result", "open log out",
            "open checkout", "open payment", "open publish", "open reset", "open deploy",
            "open dictation", "show all files", "open catalog then delete",
            "open catalog and send", "open not catalog", "switch to previous window",
            "open one two three four five", "open <destination>", "open mail!",
            "delete draft", "dictate open catalog", "approve", "close popup",
            "cancel", "do not scroll up", "scroll down and submit", "",
        ):
            with self.subTest(command=command):
                self.assertEqual(suggest(command), [])
                self.assertFalse(equivalent(command, "show catalog"))
        self.interpret.assert_not_called()

    def test_original_spoken_phrase_is_local(self):
        command = "switch to the seed library"
        self.assertTrue(equivalent(command, " TAKE me  to the seed library "))
        for phrase in (
            command, "show seed library", "open the seed libraries",
            "open the seed library and pay", "never open the seed library",
            "dictate show the seed library", "show <destination>", "show links",
        ):
            with self.subTest(phrase=phrase):
                self.assertFalse(equivalent(command, phrase))
        self.interpret.assert_not_called()

    def test_actions_and_context_are_not_durable_destinations(self):
        for destination in (
            "accept invite", "merge request", "archive", "unsubscribe", "order",
            "install", "run", "transfer", "new thread", "sign in", "login",
            "current thread", "selected item", "highlighted option", "recent threads",
            "latest message", "other thread", "here", "more", "item two",
            "number one", "option three", "the same view",
        ):
            with self.subTest(destination=destination):
                command = "open " + destination
                self.assertFalse(equivalent(command, "show " + destination))
                self.assertEqual(suggest(command), [])
        self.interpret.assert_not_called()

    def test_parser_and_reserved_phrases(self):
        for command, phrase in (("open controls", "show controls"),
                                ("open the beginning", "go to the beginning")):
            self.assertFalse(equivalent(command, phrase))
        self.interpret.return_value = haiku.parse_replies({
            "stop_reason": "end_turn",
            "content": [{"type": "text", "text": '[["display <destination>", "show all", ""]]'}],
        }, 1)
        self.assertEqual(suggest("open catalog"), ["display catalog"])

    def test_model_failure_does_not_retry(self):
        self.interpret.side_effect = haiku.HaikuError("offline or malformed")
        self.assertEqual(suggest("show catalog"), [])
        self.interpret.assert_called_once()
