"""Run with python3 -B -m unittest test_vocabulary. Synthetic databases only."""

import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import navigation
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
        paths = patch.multiple(navigation, PERSONAL=root / "personal.db",
                               PACK=root / "pack.db")
        paths.start()
        self.addCleanup(paths.stop)
        for name, path, rows in [
            ("personal", navigation.PERSONAL, [(LIBRARY, DRAWER)]),
            ("pack", navigation.PACK, [(LIBRARY, MENU), (GARDEN, MENU)]),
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
        for path in (navigation.PERSONAL, navigation.PACK):
            self.assertEqual(path.read_bytes(), path.with_suffix(".rc7").read_bytes())
        self.assertEqual(navigation.request(dict(LIBRARY, command="open catalog")),
                         dict(intent="catalog", steps=DRAWER))

    def test_live_edit_and_disabled_override(self):
        self.store.learn("browse catalog", "open catalog", **LIBRARY)
        navigation.request(dict(LIBRARY, command="open catalog", intent="catalog", save=MENU))
        self.assertEqual(self.store.resolve("browse catalog", **LIBRARY).steps, MENU)
        with closing(sqlite3.connect(navigation.PERSONAL)) as db, db:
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
        with closing(sqlite3.connect(navigation.PERSONAL)) as db, db:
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

    def test_no_in_place_migration(self):
        for path in (navigation.PERSONAL, navigation.PACK):
            with self.assertRaises(ValueError):
                Vocabulary(path, BUILTINS)


if __name__ == "__main__":
    unittest.main()
