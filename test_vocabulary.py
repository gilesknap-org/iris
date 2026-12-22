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
        request["selected"] = "next tab"
        token = navigation.request(request)["proposal"]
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

    def test_direct_and_unavailable_phrases_keep_dispatch_without_rebinding(self):
        request = dict(LIBRARY, lookupPhrase=True, checkPhrase=True)
        for command in ("open catalog", "next tab"):
            self.assertEqual(navigation.request(dict(request, command=command)), {})
        self.store.learn("bring the catalog up", "open catalog", **LIBRARY)
        away = dict(request, command="bring the catalog up", application="Other")
        self.assertEqual(navigation.request(away), {})
        self.assertEqual(navigation.request(dict(away, selected="next tab")), {"conflict": True})
        self.assertEqual(self.store.resolve(away["command"], **LIBRARY).command, "open catalog")

    def test_unfamiliar_demonstration_is_exact_and_local(self):
        words = "bring release 2 into the foreground for review"
        request = dict(LIBRARY, command=words)
        navigation.request(dict(request, intent="catalog", save=MENU))
        for options in (dict(lookupPhrase=True, checkPhrase=True), dict(correctionOnly=True)):
            self.assertEqual(navigation.request(dict(request, **options)),
                             dict(intent="catalog", steps=MENU))
        self.assertNotIn(words, navigation.request(dict(LIBRARY, command="browse", lookupPhrase=True, checkPhrase=True))["commands"])
        self.assertEqual(navigation.request(dict(GARDEN, command=words, lookupPhrase=True)), {})

    def test_only_verified_available_command_can_be_learned(self):
        request = dict(LIBRARY, command="bring up the catalog", lookupPhrase=True, checkPhrase=True)
        self.assertIn("open catalog", navigation.request(request)["commands"])
        self.assertEqual(navigation.request(dict(request, selected="open orders")), {})
        request["selected"] = "open catalog"
        result = navigation.request(request)
        self.assertEqual(result["steps"], DRAWER)
        self.assertEqual(navigation.request(dict(request, verified="wrong")), {})
        self.assertIsNone(self.store.resolve(request["command"], **LIBRARY))
        navigation.request(dict(LIBRARY, command="open catalog", intent="catalog", save=MENU))
        self.assertEqual(navigation.request(dict(request, verified=result["proposal"])), {})
        self.assertIsNone(self.store.resolve(request["command"], **LIBRARY))
        new = navigation.request(request)
        saved = navigation.request(dict(request, verified=new["proposal"]))
        match = self.store.resolve(request["command"], **LIBRARY)
        self.assertEqual(match.binding, saved["binding"])
        self.assertEqual(match.steps, MENU)

    @patch("haiku.interpret", autospec=True)
    def test_different_destination_does_not_claim_extra_wording(self, model):
        other = dict(GARDEN, application="Forecasts")
        self.store.learn("view catalog", "open catalog", **LIBRARY)
        route = dict(other, command="open collection")
        navigation.request(dict(route, intent="catalog", save=MENU))
        for phrase in ("view collection", "go to collection", "view catalog"):
            with self.subTest(phrase=phrase):
                request = dict(other, command=phrase, lookupPhrase=True, checkPhrase=True)
                expected = {} if phrase == "view catalog" else {"commands": list(navigation.BUILTINS)}
                self.assertEqual(navigation.request(request), expected)
                if phrase != "view catalog":
                    self.assertEqual(navigation.request(dict(request, selected="open collection")), {})
        self.assertEqual(navigation.request(route), dict(intent="catalog", steps=MENU))
        navigation.request(dict(LIBRARY, command="open collection", intent="catalog", save=MENU))
        self.assertEqual(navigation.request(dict(LIBRARY, command="view catalog", lookupPhrase=True)),
                         dict(command="open catalog", intent="catalog", steps=DRAWER))
        model.assert_not_called()

    def test_shared_wording_after_repair_to_different_destination(self):
        self.store.learn("display catalog", "open catalog", **LIBRARY)
        alias = dict(command="display catalog", correctable=True)
        original = navigation.request(dict(LIBRARY, **alias, lookupPhrase=True))
        replacement = [["tab", "tab", "collection"]]
        canonical = dict(LIBRARY, command="open catalog")
        navigation.request(dict(canonical, intent="collection", save=replacement))
        self.assertEqual(navigation.request(canonical), dict(intent="collection", steps=replacement))

        for extra in (True, False):
            request = dict(alias, lookupPhrase=extra, checkPhrase=True)
            self.assertEqual(navigation.request(dict(LIBRARY, **request)), {})
            away = navigation.request(dict(GARDEN, **request))
            self.assertEqual(away, dict(original, steps=MENU))

        navigation.request(dict(LIBRARY, command="show catalog", intent="catalog", save=MENU))
        for extra in (True, False):
            request = dict(LIBRARY, **alias, lookupPhrase=extra)
            self.assertEqual(navigation.request(request),
                             dict(original, command="show catalog", steps=MENU))

        # A confirmed local route for the exact phrase supersedes the shared alias.
        navigation.request(dict(LIBRARY, command="display catalog", intent="collection", save=replacement))
        for extra in (True, False):
            self.assertEqual(navigation.request(dict(LIBRARY, **alias, lookupPhrase=extra)),
                             dict(intent="collection", steps=replacement))
            self.assertEqual(navigation.request(dict(GARDEN, **alias, lookupPhrase=extra)),
                             dict(original, steps=MENU))
        other = dict(GARDEN, application="Greenhouse")
        navigation.request(dict(other, **alias, intent="collection", save=replacement))
        for extra in (True, False):
            self.assertEqual(navigation.request(dict(other, **alias, lookupPhrase=extra)),
                             dict(intent="collection", steps=replacement))
        self.assertEqual(self.store._read_alias("display catalog"), ("open catalog", "catalog", 0))

    def prepare_host(self):
        home = self.path.parent
        for module in (navigation, vocabulary, routing, haiku):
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
        # Stored aliases use their actual bindings without a wording gate.
        self.assertEqual(lookup("display orders")["command"], "open catalog")
        self.assertEqual(lookup("go to the next tab")["command"], "previous tab")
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
