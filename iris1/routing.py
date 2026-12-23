"""Local routing and visible target matching. Only the matching copy is normalized."""

import re
from dataclasses import dataclass
from difflib import SequenceMatcher

from virtual_keyboard import KEYS, MODIFIERS

WAKE = re.compile(r"(?:hey )?(iris|irs|virus|hirus|irish|iris's|aris)(?: (.+))?")
# Keep RC2's restricted aliases for known commands.
FIXED = {
    "show links",
    "dictate here",
    "clear dictation target",
    "close popup",
    "close pop up",
    "next tab",
    "previous tab",
    "scroll up",
    "scroll down",
    "scroll to top",
    "scroll to bottom",
}
NEW_TAB = re.compile(
    r"(?:(?:can|could) you (?:please )?)?open (?:a )?new (?:browser )?tab(?: please)?"
)
HELP = (
    "Say Iris off or Iris stop for standby. Say Iris, Iris on or Hey Iris to wake. "
    "Try Iris help directly. Stop dismisses Help. Click the listening icon to disconnect."
    " Hide side chat or Toggle side chat. Focus main editor or Go to main chat to return. "
    "Dictate …, Recover draft, Send it, Cancel send, Next tab, Press Tab, Click … . "
)


@dataclass(frozen=True)
class Result:
    state: str
    transcript: str
    command: str = ""


BUILTINS = {
    "next tab": "next_tab",
    "previous tab": "previous_tab",
    "cancel send": "cancel",
    "recover draft": "recover",
    "main pane": "main",
    "focus main editor": "main",
    "return to main chat": "main",
    "go to main chat": "main",
    "goto main chat": "main",
    "switch to main window": "clarify",
    "that was wrong": "correction",
}
STANDALONE = {
    "cancel": "cancel",
    "cancel all": "cancel",
    "wait": "cancel",
    "hold on": "cancel",
    "send it": "send",
    "back": "back",
    "forward": "forward",
    "help": "help",
    "stop": "stopped",
    "escape": "escape",
    "undo": "undo",
    "redo": "redo",
}
STARTERS = {
    "open",
    "close",
    "switch",
    "go",
    "next",
    "previous",
    "click",
    "select",
    "focus",
    "toggle",
    "press",
    "hit",
    "type",
    "scroll",
    "show",
    "list",
    "resize",
}
KEY_NAMES = {key.lower(): key for key in KEYS}
KEY_NAMES.update({d: "Arrow" + d.capitalize() for d in ("left", "right", "up", "down")})
KEY_NAMES.update({"return": "Enter", "esc": "Escape", "spacebar": "Space"})
MODS = {"control": "Ctrl", "ctrl": "Ctrl", "shift": "Shift", "alt": "Alt"}


def key_name(words):
    parts = [p for p in words.split() if p != "plus"]
    mods = set()
    while parts and parts[0] in MODS:
        mods.add(MODS[parts.pop(0)])
    base = KEY_NAMES.get("".join(parts))
    if base:
        return "+".join([m for m in MODIFIERS if m in mods] + [base])


def normalize(text):
    return " ".join(re.findall(r"[\w']+", text.casefold().replace("’", "'")))


def route(transcript, awake, alias=lambda phrase: None, pending=False):
    words = normalize(transcript)
    wake = WAKE.fullmatch(words)
    command = wake[2] if wake else words

    def result(state, value=""):
        return Result(state, transcript, value)

    if re.fullmatch(r"[ia]ris(?:off|loff|lov)", words) or (
        wake and command in ("off", "stop")
    ):
        return result("standby")
    if not awake and not wake:
        return None
    if words == "iris on" or (wake and not command):
        return result("listening")
    if words == "stop":
        return result("stopped")
    if (
        wake
        and wake[1] not in ("iris", "irs")
        and command.removeprefix("please ") not in FIXED | {"help"}
        and not NEW_TAB.fullmatch(command)
    ):
        if not awake:
            return None
        wake, command = None, words
    if command == "dictate" or command.startswith("dictate "):
        prefix = re.match(
            r"^\W*(?:(?:hey\W+)?(?:iris|irs)\W+)?dictate\b[,:.?!;]*\s*",
            transcript,
            re.IGNORECASE,
        )
        if prefix and transcript[prefix.end() :]:
            return result("insert", transcript[prefix.end() :])
    if pending:
        return result("reply", command)
    if command == "please help":
        return result("help")
    action = BUILTINS.get(command) or alias(command) or STANDALONE.get(command)
    if action:
        return result(action)
    verb, _, arg = command.partition(" ")
    if verb in ("press", "hit") and (key := key_name(arg)):
        return result("key", key)
    for prefix, op in (
        ("go to ", "destination"),
        ("goto ", "destination"),
        ("return to ", "destination"),
        ("hide ", "hide"),
        ("close ", "close"),
        ("toggle ", "toggle"),
        ("click ", "click"),
        ("focus ", "focus"),
        ("select ", "select"),
    ):
        if command.startswith(prefix):
            return result(op, command[len(prefix) :])
    if wake or verb in STARTERS or any(command.startswith(k + " ") for k in STANDALONE):
        return result("boundary", command)
    return result("insert", transcript)


def match(name, rows):
    """Rows already filtered by compatible role. Never break a tie by DOM order."""
    target = normalize(name)
    if not target:
        return None
    candidates = [(row, normalize(row["name"])) for row in rows if row["name"]]
    for test in (lambda n: n == target, lambda n: f" {target} " in f" {n} "):
        found = [r for r, n in candidates if test(n)]
        if found:
            return found[0] if len(found) == 1 else None

    def score(n):
        tokens = n.split()
        width = len(target.split())
        return max(
            (
                SequenceMatcher(None, target, " ".join(tokens[i : i + width])).ratio()
                for i in range(len(tokens))
            ),
            default=0,
        )

    ranked = sorted(
        ((score(n), r) for r, n in candidates), key=lambda pair: pair[0], reverse=True
    )
    if (
        ranked
        and ranked[0][0] >= 0.84
        and (len(ranked) == 1 or ranked[0][0] - ranked[1][0] >= 0.1)
    ):
        return ranked[0][1]
