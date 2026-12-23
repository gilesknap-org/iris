"""Offline dispatch contracts. Chrome exercises the actual matcher in ./check."""

import unittest

from routing import dispatch


class DispatchTests(unittest.TestCase):
    def test_extra_wording_needs_explicit_address_and_keeps_fallback(self):
        for phrase, command, fallback in [
            ("bring the forecast into view", "", "question"),
            ("could you display files", "could you display files", "question"),
            ("would you bring files into view", "", "question"),
            ("will you show files", "", "question"),
            ("could you open files", "could you open files", "navigate"),
            ("go up a page", "go up a page", "navigate"),
            ("switch to the currently snoozed thread", "switch to the currently snoozed thread", "navigate"),
            ("tab forward", "", "question"),
            ("display files", "", "question"),
            ("view forecast", "view forecast", "navigate"),
            ("scroll up page", "scroll up page", "navigate"),
            ("scroll up the page", "scroll up the page", "navigate"),
            ("switch to the previous tab", "switch to the previous tab", "navigate"),
        ]:
            shortcut, route = dispatch("Iris " + phrase, phrase, command, addressed=True)
            self.assertTrue(shortcut["whenShortcut"])
            self.assertTrue(route["lookupPhrase"])
            self.assertEqual(route["action"], fallback)
            for plan in (dispatch(phrase, phrase, command), dispatch(phrase),
                         dispatch("Irish " + phrase, "irish " + phrase, alias=phrase)):
                self.assertFalse(any("lookupPhrase" in step for step in plan))
        for phrase in ("next tab", "scroll down", "what is gravity", "scroll to bottom", "show links"):
            self.assertNotIn("lookupPhrase", dispatch(phrase, phrase, phrase, addressed=True)[-1])
        for phrase in ("dictate private notes", "why is snow white", "respond with a greeting"):
            self.assertNotIn("lookupPhrase", dispatch(phrase, phrase, addressed=True)[-1])

    def test_transcript_questions_and_panel_control(self):
        for phrase in ("add three and five", "compare threads and processes",
                       "translate good news into french", "could you translate news"):
            command = phrase if phrase.startswith("could you") else ""
            self.assertEqual(dispatch("Iris " + phrase, phrase, command, addressed=True)[-1],
                             {"action": "question"})
        phrase = "add notes panel to main pane"
        self.assertEqual(dispatch("Iris " + phrase, phrase, phrase, addressed=True)[-1]["action"],
                         "navigate")

    def test_editor_observations(self):
        for words in ("describe the current page", "open the report and explain it"):
            shortcut, editor, other = dispatch(words, words, words)
            self.assertEqual(shortcut, {"action": "shortcut", "whenShortcut": True})
            self.assertEqual(editor["action"], "dictate")
            self.assertCountEqual(editor["modes"], ["editable", "preferred", "sole", "missing", "blocked"])
            expected = {"action": "navigate", "localOnLearnedMiss": True}
            if words.startswith("open "):
                expected["lookupIntent"] = "report and explain it"
            self.assertEqual(other, expected)

    def test_commands_override_editor(self):
        for words in ("click the available book", "next project", "scroll to bottom"):
            self.assertEqual(dispatch(words, words, words)[1:], [
                {"action": "navigate", "localOnLearnedMiss": False},
            ])
        focus = "set focus to the search field"
        self.assertEqual(dispatch(focus, focus, focus)[-1], {"action": "focus", "label": "search field"})
        tab = "open a new tab " + "word " * 50
        self.assertEqual(dispatch(tab, tab), [{"action": "browser"}])

    def test_adjacent_tabs_override_editor_after_shortcuts(self):
        for words, offset in (("next tab", 1), ("previous tab", -1)):
            shortcut, route = dispatch(words, words, words)
            self.assertTrue(shortcut["whenShortcut"])
            self.assertEqual(route, {"action": "navigate", "localOnLearnedMiss": False, "tabOffset": offset})

    def test_list_scope_precedes_lookup(self):
        for words, scope in (
            ("list the visible projects that i can switch to", "projects"),
            ("could you give me a list of books i could choose from", "books"),
            ("show list of files", "files"),
            ("show the project list", "projects"),
            ("can you show me the visible books list", "books"),
        ):
            with self.subTest(words=words):
                route = dispatch(words, words, words, addressed=True)[-1]
                self.assertEqual(route, {"action": "navigate", "localOnLearnedMiss": False, "scope": scope})

    def test_demonstrated_destinations(self):
        for words, intent in (
            ("open the available book", "available book"),
            ("switch to the long term project archive", "long term project archive"),
        ):
            shortcut, route = dispatch(words, words, words)
            self.assertTrue(shortcut["whenShortcut"])
            self.assertEqual(route, {"action": "navigate", "localOnLearnedMiss": False, "lookupIntent": intent})
        words = "show the archive"
        _, editor, route = dispatch(words, words, words)
        self.assertEqual(editor["action"], "dictate")
        self.assertTrue(route["localOnLearnedMiss"])
        self.assertEqual(route["lookupIntent"], "archive")
        for words in ("show links", "open one two three four five", "open version 2", "click archive"):
            with self.subTest(words=words):
                route = dispatch(words, words, words, addressed=True)[-1]
                self.assertNotIn("lookupIntent", route)

    def test_literal_and_unmatched(self):
        for words in ("press enter", "go back", "Iris open the available book"):
            self.assertEqual(dispatch(words), [{"action": "dictate"}])
        self.assertEqual(dispatch(""), [{"action": "unmatched"}])
        for words in ("dictate private notes", "cancel all", "option two"):
            self.assertEqual(dispatch("Iris " + words, words, addressed=True)[-1]["action"], "unmatched")
        self.assertEqual(dispatch("Iris fetch it", "fetch it", addressed=True)[-1]["action"], "question")

    def test_alias_never_opens_general_questions(self):
        for words, action in (("is spreading", "dictate"), ("wait", "unmatched"), ("go back", "browser")):
            phrase = "virus " + words
            self.assertEqual(dispatch(phrase, phrase, alias=words)[-1]["action"], action)
        self.assertEqual(dispatch("Irish press tab", "irish press tab", alias="press tab")[0],
                         {"action": "shortcut", "whenShortcut": True})

    def test_addressed_requests(self):
        for words, action in (
            ("describe a sunset", "question"), ("what is visible light", "question"),
            ("which book is available", "navigate"), ("what can i click", "navigate"),
            ("can you turn on notifications", "navigate"), ("close popup", "dismiss"),
            ("dictate here", "preference"), ("show links", "navigate"),
        ):
            with self.subTest(words=words):
                result = dispatch("Iris " + words, words, words, addressed=True)
                self.assertEqual(result[-1]["action"], action)
                self.assertFalse(any(r["action"] == "dictate" for r in result))
