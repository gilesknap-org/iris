"""Offline dispatch contracts. Chrome exercises the actual matcher in ./check."""

import unittest

from routing import dispatch


class DispatchTests(unittest.TestCase):
    def test_editor_observations(self):
        for words in ("describe the current page", "open the report and explain it"):
            shortcut, editor, other = dispatch(words, words, words)
            self.assertEqual(shortcut, {"action": "shortcut", "whenShortcut": True})
            self.assertEqual(editor["action"], "dictate")
            self.assertCountEqual(editor["modes"], ["editable", "preferred", "sole", "missing", "blocked"])
            self.assertEqual(other, {"action": "navigate", "localOnLearnedMiss": True})

    def test_commands_override_editor(self):
        for words in ("open the available book", "next project", "scroll to bottom"):
            self.assertEqual(dispatch(words, words, words)[1:], [
                {"action": "navigate", "localOnLearnedMiss": False},
            ])
        focus = "set focus to the search field"
        self.assertEqual(dispatch(focus, focus, focus)[-1], {"action": "focus", "label": "search field"})
        tab = "open a new tab " + "word " * 50
        self.assertEqual(dispatch(tab, tab), [{"action": "browser"}])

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
