"""Exercise the teaching protocol through the real interpreter, offline."""

import json
import unittest
from unittest.mock import patch

import haiku
from teaching import teaching_reply


class TeachingTests(unittest.TestCase):
    def setUp(self):
        self.turn = {
            "goal": "open atlas",
            "turns": [{"user": "inside the drawer"}],
            "steps": [["pane", "button", "show drawer"]],
            "controls": [["tab", "tab", "atlas"]],
        }
        key = patch.object(haiku, "api_key", return_value="fixture")
        transport = patch.object(haiku.http.client, "HTTPSConnection")
        self.addCleanup(key.stop)
        self.addCleanup(transport.stop)
        key.start()
        self.connection = transport.start().return_value
        self.response = self.connection.getresponse.return_value
        self.response.status = 200

    def reply(self, triple, **kwargs):
        self.response.read.return_value = json.dumps({
            "stop_reason": "end_turn",
            "content": [{"type": "text", "text": json.dumps([triple])}],
        })
        return teaching_reply(self.turn, interpret=haiku.interpret, **kwargs)

    def content(self):
        body = json.loads(self.connection.request.call_args.args[2])
        return body["messages"][0]["content"]

    def test_contract(self):
        for reply in (["ask", "", "Which view?"], ["suggest", "0", ""],
                      ["review", "", ""], ["refresh", "", ""], ["visual", "", ""]):
            self.assertEqual(self.reply(reply), reply)
        self.assertEqual(json.loads(self.content()), {"requests": [dict(self.turn, followUp=False)]})

    def test_revision_needs_a_recorded_destination(self):
        revision = ["revise", "", "Try another view?"]
        with self.assertRaises(ValueError):
            self.reply(revision)
        self.turn["steps"].append(["tab", "tab", "atlas"])
        self.assertEqual(self.reply(revision), revision)

    def test_visual_request_alone_sends_no_image(self):
        self.turn.update(requestVisual=True, image="ignored", correction="local token")
        self.reply(["ask", "", "Which panel?"])
        request, = json.loads(self.content())["requests"]
        self.assertTrue(request["followUp"])
        self.assertNotIn("image", request)
        self.assertNotIn("correction", request)
        for verb in ("refresh", "visual"):
            with self.assertRaises(ValueError):
                self.reply([verb, "", ""])

    def test_authorized_image_is_transient(self):
        image = dict(width=8, height=8, sx=1, sy=1, data="fictional")
        self.reply(["suggest", "0", ""], image=image)
        picture, _ = self.content()
        self.assertEqual(picture["source"]["data"], image["data"])
        self.reply(["refresh", "", ""])
        self.assertNotIn("fictional", self.content())

    def test_invalid_or_actionable_output(self):
        self.turn["steps"] = []
        for reply in (["review", "", ""], ["save", "", ""], ["teach", "", ""],
                      ["open", "0", ""], ["point", "4,4", ""], ["suggest", "1", ""],
                      ["suggest", "-1", ""], ["suggest", "0", "execute"],
                      ["ask", "", " "], ["revise", "", "Another?"], ["visual", "yes", ""]):
            with self.subTest(reply=reply), self.assertRaises(ValueError):
                self.reply(reply)

    def test_outage_propagates_for_retry(self):
        self.response.status = 503
        with self.assertRaises(haiku.HaikuError):
            self.reply(["teach", "", ""])


if __name__ == "__main__":
    unittest.main()
