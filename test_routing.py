"""Offline dispatch contracts. Chrome exercises the actual matcher in ./check."""

import unittest

from routing import dispatch


class DispatchTests(unittest.TestCase):
    def test_unresolved_requests_have_the_same_capabilities(self):
        for words in ("describe this page", "explain this page", "what is visible light",
                      "could you open files", "would you open files", "bring the forecast into view",
                      "add three and five", "render good news in French", "focus on my notes"):
            for command in ("", words):
                route = dispatch("Iris " + words, words, command, addressed=True)[-1]
                self.assertTrue(route["lookupPhrase"], words)
                self.assertNotEqual(route["action"], "dictate")
            self.assertFalse(any(r.get("lookupPhrase") for r in dispatch(words, words, words)))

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

    def test_editor_prose_boundary_only_applies_without_address(self):
        for words in ("open an issue to fix the login bug",
                      "focus on the tests before you fix the code",
                      "open a discussion about our plans for the summer exhibition next year"):
            editor = dispatch(words, words, words)[1]
            self.assertEqual(editor["action"], "dictate")
            self.assertIn("editable", editor["modes"])
            addressed = dispatch("Iris " + words, words, words, addressed=True)
            self.assertTrue(addressed[-1]["lookupPhrase"])
            self.assertFalse(any(action["action"] == "dictate" for action in addressed))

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
            ("open version 2", "version 2"),
            ("open one two three four five", "one two three four five"),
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
        for words in ("show links", "click archive"):
            with self.subTest(words=words):
                route = dispatch(words, words, words, addressed=True)[-1]
                self.assertNotIn("lookupIntent", route)

    def test_literal_and_unmatched(self):
        for words in ("press enter", "go back", "Iris open the available book"):
            self.assertEqual(dispatch(words), [{"action": "dictate"}])
        self.assertEqual(dispatch(""), [{"action": "unmatched"}])
        for words in ("dictate private notes", "cancel all", "option two"):
            self.assertEqual(dispatch("Iris " + words, words, addressed=True)[-1]["action"], "unmatched")
        self.assertEqual(dispatch("Iris fetch it", "fetch it", addressed=True)[-1]["action"], "navigate")

    def test_alias_never_opens_general_questions(self):
        for words, action in (("is spreading", "dictate"), ("wait", "unmatched"), ("go back", "browser")):
            phrase = "virus " + words
            self.assertEqual(dispatch(phrase, phrase, alias=words)[-1]["action"], action)
        self.assertEqual(dispatch("Irish press tab", "irish press tab", alias="press tab")[0],
                         {"action": "shortcut", "whenShortcut": True})

    def test_addressed_requests(self):
        for words, action in (
            ("which book is available", "navigate"), ("what can i click", "navigate"),
            ("can you turn on notifications", "navigate"), ("close popup", "dismiss"),
            ("dictate here", "preference"), ("show links", "navigate"),
        ):
            with self.subTest(words=words):
                result = dispatch("Iris " + words, words, words, addressed=True)
                self.assertEqual(result[-1]["action"], action)
                self.assertFalse(any(r["action"] == "dictate" for r in result))
