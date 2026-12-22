"""Run with python3 -B -m unittest test_vocabulary. Synthetic databases only."""

import json
import shutil
import sqlite3
import struct
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import haiku
import routing
import synonyms
import navigation
import vocabulary
from vocabulary import Conflict, Match, Vocabulary

LIBRARY = dict(origin="https://library.test", application="Library")
GARDEN = dict(origin="https://garden.test", application="Nursery")
DRAWER = [["pane", "button", "browse"], ["tab", "tab", "catalog"]]
MENU = [["chooser", "button", "stock"], ["menu", "menuitem", "catalog"]]
BUILTINS = {"next tab": "tab.next", "previous tab": "tab.previous"}


class VocabularyTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        paths = patch.multiple(vocabulary, PERSONAL=root / "personal.db",
                               PACK=root / "pack.db")
        paths.start()
        self.addCleanup(paths.stop)
        for name, path, rows in [
            ("personal", vocabulary.PERSONAL, [(LIBRARY, DRAWER)]),
            ("pack", vocabulary.PACK, [(LIBRARY, MENU), (GARDEN, MENU)]),
        ]:
            original = root / (name + ".rc7")
            with closing(sqlite3.connect(original)) as db, db:
                db.executescript(navigation.SCHEMA)
                for scope, steps in rows:
                    navigation.write(db, scope["origin"], scope["application"],
                                     "open catalog", "catalog", steps)
            shutil.copyfile(original, path)
        self.path = root / "vocabulary.db"
        self.store = Vocabulary(self.path, BUILTINS)

    def test_correction_removes_only_the_exact_replayed_alias(self):
        self.store.learn("display catalog", "open catalog", **LIBRARY)
        self.store.learn("show catalog", "open catalog", **LIBRARY)
        request = dict(LIBRARY, command="display catalog", lookupPhrase=True, correctable=True)
        binding = navigation.request(request)["binding"]
        with sqlite3.connect(self.path) as db:
            db.execute("UPDATE aliases SET command='show catalog' WHERE phrase='display catalog'")
        self.assertFalse(navigation.request(dict(request, removeBinding=binding))["removed"])
        with sqlite3.connect(self.path) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM aliases").fetchone(), (2,))
            db.execute("UPDATE aliases SET command='open catalog' WHERE phrase='display catalog'")
        self.assertTrue(navigation.request(dict(request, removeBinding=binding))["removed"])
        self.assertFalse(navigation.request(dict(request, removeBinding=binding))["removed"])
        self.assertEqual(navigation.request(request), {})
        self.assertEqual(self.store.resolve("show catalog", **LIBRARY).steps, DRAWER)
        self.assertEqual(self.store.resolve("open catalog", **LIBRARY).steps, DRAWER)

    def test_correct_newly_verified_builtin(self):
        request = dict(LIBRARY, command="tab forward", lookupPhrase=True, checkPhrase=True)
        token = navigation.request(request)["eligible"]
        binding = navigation.request(dict(request, verified=token))["binding"]
        self.assertTrue(navigation.request(dict(request, removeBinding=binding))["removed"])
        self.assertIsNone(self.store.resolve("tab forward", **LIBRARY))
        self.assertEqual(self.store.resolve("next tab", **LIBRARY).intent, "tab.next")

    def test_corrected_demo_is_scoped_and_stale_review_cannot_replace_it(self):
        request = dict(LIBRARY, command="display catalog", correctable=True, lookupPhrase=True)
        save = dict(request, correction="", intent="catalog", save=DRAWER)
        self.assertTrue(navigation.request(save)["saved"])
        self.assertFalse(navigation.request(dict(save, save=MENU))["saved"])
        self.assertEqual(navigation.request(request)["steps"], DRAWER)
        self.assertEqual(navigation.request(dict(request, **GARDEN)), {})
        self.assertEqual(navigation.request(dict(request, application="Other")), {})

    def native(self, scope, command, **fields):
        home = self.path.parent
        data = json.dumps(dict(scope, command=command, **fields)).encode()
        reply = subprocess.check_output(
            [sys.executable, "-B", home / "navigation.py"], env={"HOME": str(home)},
            input=struct.pack("=I", len(data)) + data,
        )
        self.assertEqual(struct.unpack("=I", reply[:4]), (len(reply) - 4,))
        return json.loads(reply[4:])

    @patch("haiku.interpret", autospec=True)
    def test_learn_saved_wording(self, model):
        route = dict(LIBRARY, command="open reading room")
        navigation.request(dict(route, learn=True))
        navigation.request(dict(route, intent="reading room", save=DRAWER))
        navigation.request(dict(GARDEN, command="show reading room", intent="stock", save=MENU))
        model.assert_not_called()
        model.return_value = [["show <destination>", "switch to <destination>", "view <destination>"]]
        navigation.request(dict(route, learn=True))
        model.assert_called_once()
        self.assertEqual(model.call_args.args, (None, ["open <destination>"]))
        self.assertEqual(set(model.call_args.kwargs), {"prompt", "report"})
        prompt = model.call_args.kwargs["prompt"]
        self.assertNotIn("reading room", prompt)
        self.assertIn("switch to <destination>", prompt)
        for verb in ("view", "display", "go to", "take me to"):
            self.assertIn(verb + " <destination>", prompt)
        alias = dict(LIBRARY, command="switch to reading room")
        self.assertEqual(navigation.request(alias),
                         dict(intent="reading room", steps=DRAWER, command=route["command"]))
        self.assertEqual(navigation.request(dict(LIBRARY, command="show reading room")), {})
        broad = dict(LIBRARY, command="view reading room", lookupPhrase=True)
        self.assertEqual(navigation.request(broad), navigation.request(alias))
        self.assertEqual(navigation.request(dict(GARDEN, command=alias["command"])), {})
        navigation.request(dict(alias, learn=True))
        model.assert_called_once()

    @patch("haiku.interpret", autospec=True)
    def test_wording_failure_preserves_exact_route(self, model):
        route = dict(LIBRARY, command="open orchard")
        navigation.request(dict(route, intent="orchard", save=MENU))
        model.side_effect = [haiku.HaikuError("offline"),
                             [["show orchard", "open elsewhere", "show <destination> then send"]]]
        for attempt in (1, 2):
            navigation.request(dict(route, learn=True))
            self.assertEqual(navigation.request(route), dict(intent="orchard", steps=MENU))
            self.assertEqual(model.call_count, attempt)
            with closing(sqlite3.connect(self.path)) as db:
                self.assertEqual(db.execute("SELECT * FROM aliases").fetchall(), [])

    @patch("haiku.interpret", autospec=True)
    def test_assisted_wording_requires_verified_binding(self, model):
        request = dict(LIBRARY, command="display catalog", lookupPhrase=True, checkPhrase=True)
        for phrase in ("display meadow", "display catalog then send", "next tab"):
            self.assertEqual(navigation.request(dict(request, command=phrase)), {})
        self.assertEqual(navigation.request(dict(request, application="Other")), {})
        model.assert_not_called()
        model.return_value = [["match", "open <destination>", ""]]
        for spoken, visible in (("view catalog", "view catalog"), ("take me to catalog", "go to catalog")):
            self.assertEqual(navigation.request(dict(request, command=spoken))["visibleCommand"], visible)
        binding = navigation.request(request)["eligible"]
        self.assertEqual(navigation.request(dict(request, identify="stale")), {"declined": True})
        model.assert_not_called()
        reply = navigation.request(dict(request, identify=binding))
        self.assertEqual(reply["proposal"], binding)
        self.assertEqual(reply["steps"], DRAWER)
        self.assertIsNone(self.store.resolve("display catalog", **LIBRARY))
        self.assertEqual(model.call_args.args, (None, ["display <destination>"]))
        self.assertEqual(set(model.call_args.kwargs), {"prompt", "report"})
        self.assertFalse(model.call_args.kwargs["report"])
        for private in ("catalog", "Library", "browse", "library.test"):
            self.assertNotIn(private, model.call_args.kwargs["prompt"])
        verified = dict(request, verified=reply["proposal"])
        navigation.request(dict(LIBRARY, command="open catalog", intent="catalog", save=MENU))
        navigation.request(verified)
        self.assertIsNone(self.store.resolve("display catalog", **LIBRARY))
        navigation.request(dict(LIBRARY, command="open catalog", intent="catalog", save=DRAWER))
        navigation.request(verified)
        self.assertEqual(navigation.request(request)["steps"], DRAWER)
        self.assertEqual(navigation.request(dict(request, **GARDEN))["steps"], MENU)
        model.assert_called_once()

    @patch("haiku.interpret", autospec=True)
    def test_assistance_stops_on_decline_or_conflict(self, model):
        request = dict(LIBRARY, command="tab forward", lookupPhrase=True, checkPhrase=True)
        model.side_effect = [
            [["decline", "", ""]], [["match", "previous tab", ""]],
            [["match", "next tab", "submit"]], [["click", "next tab", ""]],
            haiku.HaikuError("offline"),
        ]
        candidate = navigation.request(request)
        self.assertIsNone(candidate["visibleCommand"])
        request["identify"] = candidate["eligible"]
        model.assert_not_called()
        for count in range(1, 6):
            self.assertEqual(navigation.request(request), {"declined": True})
            self.assertEqual(model.call_count, count)
            self.assertIsNone(self.store.resolve("tab forward", **LIBRARY))
        navigation.request(dict(LIBRARY, command="show catalog", intent="catalog", save=MENU))
        self.assertEqual(navigation.request(dict(request, command="view catalog")), {"conflict": True})
        self.assertEqual(model.call_count, 5)

    def prepare_host(self):
        home = self.path.parent
        for module in (navigation, vocabulary, routing, synonyms, haiku):
            shutil.copy(module.__file__, home)
        shutil.copy(vocabulary.PACK, home / "knowledge.db")
        data = home / ".local/share/iris"
        return data

    def test_native_extra_phrases(self):
        data = self.prepare_host()
        store = Vocabulary(self.path, navigation.BUILTINS)
        for phrase, command in [
            ("tab forward", "next tab"), ("tab back", "previous tab"),
            ("scroll the page up", "scroll up"), ("scroll down the page", "scroll down"),
            ("display catalog", "open catalog"), ("display orders", "open catalog"),
            ("go to the next tab", "previous tab"),
        ]:
            store.learn(phrase, command, **LIBRARY)
        data.mkdir(parents=True)
        aliases = data / "vocabulary.db"
        shutil.copy(self.path, aliases)

        def lookup(phrase, scope=LIBRARY):
            return self.native(scope, phrase, lookupPhrase=True)

        for phrase, command, offset in [
            ("tab forward", "next tab", 1), ("tab back", "previous tab", -1),
            ("scroll the page up", "scroll up", None), ("scroll down the page", "scroll down", None),
        ]:
            result = lookup(phrase, GARDEN)
            self.assertEqual(result["command"], command)
            self.assertEqual(result["builtin"].get("tabOffset"), offset)
        self.assertEqual(lookup("display catalog"), dict(command="open catalog", intent="catalog", steps=MENU))
        self.assertEqual(lookup("display catalog", dict(LIBRARY, application="Other")), {})
        other = dict(GARDEN, application="Shop")
        self.native(other, "show catalog", intent="catalog", save=DRAWER)
        self.assertEqual(lookup("display catalog", other),
                         dict(command="show catalog", intent="catalog", steps=DRAWER))
        self.assertEqual(lookup("view catalog"), {})
        for phrase in ("display orders", "go to the next tab"):
            self.assertEqual(lookup(phrase), {"conflict": True})
        with closing(sqlite3.connect(aliases)) as db, db:
            db.execute("UPDATE aliases SET builtin=0 WHERE phrase='tab forward'")
            db.execute("UPDATE aliases SET intent='scroll.up' WHERE phrase='scroll down the page'")
        self.native(LIBRARY, "display catalog", intent="orders", save=DRAWER)
        for phrase in ("tab forward", "scroll down the page", "display catalog"):
            self.assertEqual(lookup(phrase), {"conflict": True})

    def test_native_route_replay(self):
        data = self.prepare_host()
        aliases = data / "vocabulary.db"
        self.assertEqual(self.native(LIBRARY, "open catalog"),
                         dict(intent="catalog", steps=MENU))
        self.assertFalse(data.exists())
        self.assertEqual(self.native(LIBRARY, "open catalog", intent="catalog", save=DRAWER),
                         {"saved": True})
        self.assertFalse(aliases.exists())
        self.store.learn("switch to inventory", "open catalog", **LIBRARY)
        shutil.copy(self.path, aliases)
        for scope, steps in [(LIBRARY, DRAWER), (GARDEN, MENU)]:
            self.assertEqual(self.native(scope, "switch to inventory"),
                             dict(command="open catalog", intent="catalog", steps=steps))
        for scope in [dict(LIBRARY, application=""), dict(GARDEN, origin=LIBRARY["origin"])]:
            self.assertEqual(self.native(scope, "switch to inventory"), {})
        self.native(GARDEN, "switch to inventory", intent="inventory", save=DRAWER)
        self.assertEqual(self.native(GARDEN, "switch to inventory"), {"conflict": True})
        with closing(sqlite3.connect(data / "navigation.db")) as db, db:
            db.execute("UPDATE routes SET enabled=0 WHERE command='open catalog'")
        for command in ["open catalog", "switch to inventory"]:
            self.assertEqual(self.native(LIBRARY, command), {})
        aliases.write_bytes(b"unreadable store")
        self.assertEqual(self.native(GARDEN, "open catalog"), dict(intent="catalog", steps=MENU))
        self.assertEqual(self.native(GARDEN, "switch to inventory"),
                         dict(intent="inventory", steps=DRAWER))
        self.assertEqual(aliases.read_bytes(), b"unreadable store")
        aliases.unlink()
        self.assertEqual(self.native(GARDEN, "switch to inventory"),
                         dict(intent="inventory", steps=DRAWER))
        self.assertFalse(aliases.exists())

    def test_restart_and_rc7_rollback(self):
        self.store.learn(" Browse   Catalog ", "open catalog", **LIBRARY)
        self.store.learn("tab forward", "next tab", **LIBRARY)
        restarted = Vocabulary(self.path, BUILTINS)
        for scope, steps in [(LIBRARY, DRAWER), (GARDEN, MENU)]:
            for phrase in ("browse catalog", "open catalog"):
                self.assertEqual(restarted.resolve(phrase, **scope),
                                 Match("catalog", "open catalog", steps))
            for phrase in ("tab forward", "next tab"):
                self.assertEqual(restarted.resolve(phrase, **scope),
                                 Match("tab.next", "next tab"))
        for scope in [dict(LIBRARY, application=""), dict(GARDEN, application="Library"),
                      dict(LIBRARY, origin="https://other.test")]:
            self.assertIsNone(restarted.resolve("browse catalog", **scope))

        self.path.unlink()
        for path in (vocabulary.PERSONAL, vocabulary.PACK):
            self.assertEqual(path.read_bytes(), path.with_suffix(".rc7").read_bytes())
        self.assertEqual(navigation.request(dict(LIBRARY, command="open catalog")),
                         dict(intent="catalog", steps=DRAWER))

    def test_live_edit_and_disabled_override(self):
        self.store.learn("browse catalog", "open catalog", **LIBRARY)
        navigation.request(dict(LIBRARY, command="open catalog", intent="catalog", save=MENU))
        self.assertEqual(self.store.resolve("browse catalog", **LIBRARY).steps, MENU)
        with closing(sqlite3.connect(vocabulary.PERSONAL)) as db, db:
            db.execute("UPDATE routes SET enabled=0")
        self.assertIsNone(self.store.resolve("browse catalog", **LIBRARY))
        with self.assertRaises(Conflict):
            self.store.learn("open catalog", "next tab", **LIBRARY)

    def test_conflicts_do_not_overwrite(self):
        self.store.learn("tab forward", "next tab", **LIBRARY)
        for phrase in (" TAB  forward ", "previous tab", "open catalog"):
            with self.assertRaises(Conflict):
                self.store.learn(phrase, "previous tab", **dict(GARDEN, application=""))
        for command in ("unknown", "tab forward"):
            with self.assertRaises(ValueError):
                self.store.learn("another", command, **LIBRARY)
        self.assertIsNone(self.store.resolve("another", **LIBRARY))
        self.assertEqual(self.store.resolve("tab forward", **LIBRARY).intent, "tab.next")
        with self.assertRaises(Conflict):
            Vocabulary(self.path, {**BUILTINS, "Next Tab": "tab.previous"})
        for key in ("next tab", "tab forward"):
            changed = Vocabulary(self.path, {**BUILTINS, key: "tab.previous"})
            with self.assertRaises(Conflict):
                changed.resolve("tab forward", **LIBRARY)

    def test_site_specific_route_does_not_disable_shared_words_elsewhere(self):
        self.store.learn("browse catalog", "open catalog", **LIBRARY)
        self.store.learn(" Browse Catalog ", "open catalog", **LIBRARY)
        other = dict(GARDEN, application="Shop")
        navigation.request(dict(other, command="browse catalog", intent="stock", save=MENU))
        self.assertEqual(self.store.resolve("browse catalog", **other),
                         Match("stock", "browse catalog", MENU))
        self.assertEqual(self.store.resolve("browse catalog", **LIBRARY).steps, DRAWER)
        self.assertEqual(self.store.resolve("browse catalog", **GARDEN).steps, MENU)
        navigation.request(dict(LIBRARY, command="browse catalog", intent="stock", save=MENU))
        with closing(sqlite3.connect(vocabulary.PERSONAL)) as db, db:
            db.execute("UPDATE routes SET enabled=0 WHERE command='browse catalog'")
        self.assertIsNone(self.store.resolve("browse catalog", **LIBRARY))
        self.assertEqual(self.store.resolve("browse catalog", **GARDEN).steps, MENU)

    def test_equivalent_direct_commands(self):
        navigation.request(dict(GARDEN, command="show catalog", intent="catalog", save=DRAWER))
        self.store.learn("show catalog", "open catalog", **LIBRARY)
        self.assertEqual(self.store.resolve("show catalog", **GARDEN),
                         Match("catalog", "show catalog", DRAWER))
        self.assertEqual(self.store.resolve("show catalog", **LIBRARY).command, "open catalog")
        self.store.learn("tab forward", "next tab", **LIBRARY)
        updated = Vocabulary(self.path, {**BUILTINS, "tab forward": "tab.next"})
        updated.learn("tab forward", "next tab", **GARDEN)
        self.assertEqual(updated.resolve("tab forward", **GARDEN), Match("tab.next", "tab forward"))

    def test_route_conflicts(self):
        self.store.learn("browse catalog", "open catalog", **LIBRARY)
        navigation.request(dict(GARDEN, command="open catalog", intent="orders", save=MENU))
        with self.assertRaises(Conflict):
            self.store.resolve("browse catalog", **GARDEN)
        ambiguous = Vocabulary(self.path, {"open catalog": "catalog"})
        with self.assertRaises(Conflict):
            ambiguous.resolve("open catalog", **LIBRARY)
        navigation.request(dict(LIBRARY, command="browse catalog", intent="other", save=MENU))
        with self.assertRaises(Conflict):
            self.store.resolve("browse catalog", **LIBRARY)

        with self.assertRaises(Conflict):
            self.store.learn("browse catalog", "open catalog", **LIBRARY)

    def test_alias_cannot_switch_to_builtin_with_same_intent(self):
        self.store.learn("browse catalog", "open catalog", **LIBRARY)
        changed = Vocabulary(self.path, {"open catalog": "catalog"})
        with self.assertRaises(Conflict):
            changed.resolve("browse catalog", **dict(LIBRARY, application=""))

    def test_shared_intent_with_different_local_commands(self):
        with closing(sqlite3.connect(vocabulary.PACK)) as db, db:
            db.execute("UPDATE routes SET command='show catalog' WHERE origin=?",
                       (GARDEN["origin"],))
        self.store.learn("display catalog", "open catalog", **LIBRARY)
        self.store.learn("display catalog", "show catalog", **GARDEN)
        restarted = Vocabulary(self.path, BUILTINS)
        self.assertEqual(restarted.resolve("display catalog", **GARDEN),
                         Match("catalog", "show catalog", MENU))
        self.assertEqual(restarted.resolve("display catalog", **LIBRARY),
                         Match("catalog", "open catalog", DRAWER))
        for scope in [dict(GARDEN, application=""), dict(LIBRARY, application="Nursery")]:
            self.assertIsNone(restarted.resolve("display catalog", **scope))

        navigation.request(dict(GARDEN, command="show catalog", intent="catalog", save=DRAWER))
        with closing(sqlite3.connect(vocabulary.PERSONAL)) as db, db:
            db.execute("UPDATE routes SET enabled=0 WHERE command='show catalog'")
        self.assertIsNone(restarted.resolve("display catalog", **GARDEN))

    def test_personal_repair_overrides_other_pack_wording(self):
        with closing(sqlite3.connect(vocabulary.PACK)) as db, db:
            navigation.write(db, GARDEN["origin"], GARDEN["application"],
                             "show catalog", "catalog", MENU)
        self.store.learn("display catalog", "open catalog", **GARDEN)
        navigation.request(dict(GARDEN, command="open catalog", intent="catalog", save=DRAWER))
        self.assertEqual(self.store.resolve("display catalog", **GARDEN).steps, DRAWER)
        self.store.learn("view catalog", "open catalog", **GARDEN)
        self.assertEqual(self.store.resolve("view catalog", **GARDEN).steps, DRAWER)

    def test_original_wording_has_another_local_meaning(self):
        self.store.learn("display catalog", "open catalog", **LIBRARY)
        navigation.request(dict(GARDEN, command="open catalog", intent="orders", save=DRAWER))
        navigation.request(dict(GARDEN, command="show catalog", intent="catalog", save=MENU))
        self.store.learn("display catalog", "show catalog", **GARDEN)
        self.assertEqual(self.store.resolve("display catalog", **GARDEN),
                         Match("catalog", "show catalog", MENU))

    def test_disabled_route_and_retired_builtin(self):
        self.store.learn("tab forward", "next tab", **LIBRARY)
        navigation.request(dict(GARDEN, command="next tab", intent="catalog", save=DRAWER))
        with closing(sqlite3.connect(vocabulary.PERSONAL)) as db, db:
            db.execute("UPDATE routes SET enabled=0 WHERE command='next tab'")
        self.assertEqual(self.store.resolve("tab forward", **GARDEN),
                         Match("tab.next", "next tab"))
        navigation.request(dict(LIBRARY, command="tab forward", intent="catalog", save=MENU))
        with self.assertRaises(Conflict):
            self.store.resolve("tab forward", **LIBRARY)
        self.assertEqual(Vocabulary(self.path, {}).resolve("tab forward", **LIBRARY),
                         Match("catalog", "tab forward", MENU))

    def test_equivalent_steps_and_ambiguous_implementations(self):
        navigation.request(dict(GARDEN, command="open catalog", intent="catalog", save=MENU))
        self.store.learn("display catalog", "open catalog", **LIBRARY)
        navigation.request(dict(GARDEN, command="show catalog", intent="catalog", save=MENU))
        self.store.learn("display catalog", "show catalog", **GARDEN)
        self.assertEqual(self.store.resolve("display catalog", **GARDEN).steps, MENU)
        navigation.request(dict(GARDEN, command="show catalog", intent="catalog", save=DRAWER))
        with self.assertRaises(Conflict):
            self.store.resolve("display catalog", **GARDEN)
        with self.assertRaises(Conflict):
            self.store.learn("view catalog", "show catalog", **GARDEN)
        self.assertIsNone(self.store.resolve("view catalog", **GARDEN))
        self.assertEqual(self.store.resolve("show catalog", **GARDEN).steps, DRAWER)

    def test_disabled_original_blocks_other_wording(self):
        self.store.learn("display catalog", "open catalog", **LIBRARY)
        with closing(sqlite3.connect(vocabulary.PERSONAL)) as db, db:
            db.execute("UPDATE routes SET enabled=0")
        navigation.request(dict(LIBRARY, command="show catalog", intent="catalog", save=DRAWER))
        self.assertIsNone(self.store.resolve("display catalog", **LIBRARY))
        with self.assertRaises(Conflict):
            self.store.learn("display catalog", "show catalog", **LIBRARY)

    def test_builtin_wording_stays_within_kind(self):
        self.store.learn("tab forward", "next tab", **LIBRARY)
        self.store.learn("display catalog", "open catalog", **LIBRARY)
        changed = Vocabulary(self.path, {"advance tab": "tab.next", "list items": "catalog"})
        changed.learn("tab forward", "advance tab", **GARDEN)
        self.assertEqual(changed.resolve("tab forward", **GARDEN),
                         Match("tab.next", "advance tab"))
        other = dict(GARDEN, application="Shop")
        self.assertIsNone(changed.resolve("display catalog", **other))
        navigation.request(dict(other, command="advance", intent="tab.next", save=MENU))
        self.assertIsNone(Vocabulary(self.path, {}).resolve("tab forward", **other))

    def test_alias_schema_versions(self):
        self.store.learn("display catalog", "open catalog", **LIBRARY)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone(), (1,))
            db.execute("PRAGMA user_version = 0")
        reopened = Vocabulary(self.path, BUILTINS)
        self.assertEqual(reopened.resolve("display catalog", **LIBRARY).steps, DRAWER)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone(), (1,))
            db.execute("PRAGMA user_version = 2")
        with self.assertRaises(ValueError):
            Vocabulary(self.path, BUILTINS)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone(), (2,))

    def test_unrecognized_unversioned_store_is_untouched(self):
        other = self.path.with_name("other.db")
        with closing(sqlite3.connect(other)) as db:
            db.execute("CREATE TABLE aliases (phrase TEXT PRIMARY KEY)")
        before = other.read_bytes()
        with self.assertRaises(ValueError):
            Vocabulary(other, BUILTINS)
        self.assertEqual(other.read_bytes(), before)

    def test_no_in_place_migration(self):
        for path in (vocabulary.PERSONAL, vocabulary.PACK):
            with self.assertRaises(ValueError):
                Vocabulary(path, BUILTINS)


if __name__ == "__main__":
    unittest.main()
