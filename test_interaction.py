"""Synthetic speech controls. No microphone, page or model required."""

import unittest

from interaction import interaction


class InteractionTests(unittest.TestCase):
    def test_correction_needs_an_explicit_address(self):
        words = "that was wrong"
        self.assertEqual(interaction("Iris, " + words, addressed=True, phrase=words),
                         {"correct": True})
        self.assertEqual(interaction(words, phrase=words), {})
        self.assertEqual(interaction("Irish " + words, aliasPhrase=words), {})
        self.assertEqual(interaction("Iris " + words), {})

    def test_complete_reply(self):
        self.assertEqual(interaction("  YES?! ", phrase="yes"), {"confirm": True, "teach": "yes"})
        self.assertEqual(interaction("No.", phrase="no"), {"confirm": False, "teach": "no"})
        self.assertEqual(interaction("Done!", phrase="done"), {"teach": "done"})
        for transcript in ("Iris yes", "please yes", "yes, please", "yes…"):
            self.assertEqual(interaction(transcript, phrase="yes"), {})

    def test_literal_and_empty_speech(self):
        # A dictation escape has already been stripped from the transcript.
        for transcript in ("yes", "done", "cancel", "press enter", ""):
            self.assertEqual(interaction(transcript), {})
        self.assertEqual(interaction("", phrase=""), {"noise": True})
        self.assertEqual(interaction("...", phrase=""), {})

    def test_destination_requires_short_explicit_answer(self):
        words = "i mean the third"
        self.assertEqual(interaction("Iris " + words, phrase=words, addressed=True),
                         {"destination": "the third"})
        self.assertEqual(interaction(words, phrase=words), {})
        self.assertEqual(interaction("Irish " + words, phrase="irish " + words, aliasPhrase=words), {})
        for answer in ("yes", "send it", "word " * 11, "x" * 81):
            phrase = "i mean " + answer
            self.assertEqual(interaction("Iris " + phrase, phrase=phrase, addressed=True), {})

    def test_overlapping_prompts(self):
        self.assertEqual(interaction("Cancel!", draft="cancel"), {
            "confirm": False, "teach": "cancel", "draft": "erase",
            "cancelChoice": True, "cancelHint": True,
        })
        self.assertEqual(interaction("Back", phrase="back"), {
            "confirm": False, "cancelChoice": True, "cancelHint": True,
        })
        self.assertEqual(interaction("Irish never mind", phrase="irish never mind",
                                     aliasPhrase="never mind"), {"cancelChoice": True})
        self.assertEqual(interaction("Escape", phrase="escape"), {"cancelHint": True})

    def test_draft_controls(self):
        for words, action in (("send it", "explicit"), ("cancel all", "clear"),
                              ("wait", "hold"), ("hold on", "hold"), ("cancel send", "hold")):
            self.assertEqual(interaction(words, draft=words), {"draft": action})
            addressed = interaction("Iris " + words, phrase=words, addressed=True)
            self.assertEqual(addressed, {"draft": "holdInterrupted"} if action == "hold" else {})
        self.assertEqual(interaction("please wait", phrase="wait"), {})
        self.assertEqual(interaction("Irish wait", phrase="irish wait", aliasPhrase="wait"),
                         {"draft": "holdInterrupted"})
        for words in ("press enter", "hit enter"):
            self.assertEqual(interaction(words, phrase=words), {"draft": "now"})
        self.assertEqual(interaction("enter", phrase="enter"), {})
