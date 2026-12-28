"""Local routing and visible target matching. Only the matching copy is normalized."""

import re
from dataclasses import dataclass
from difflib import SequenceMatcher

from virtual_keyboard import KEYS, MODIFIERS

WAKE = re.compile(r"(?:hey )?(iris|irs|i risk|virus|hirus|irish|iris's|aris)(?: (.+))?")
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


@dataclass(frozen=True)
class Scroll:
    pane: str | None = ""  # Empty selects the default, None reuses the element.
    direction: str = ""
    size: float = 0.8


@dataclass(frozen=True)
class Result:
    state: str
    transcript: str
    command: str = ""
    scroll: Scroll | None = None


NAVIGATION = {
    "next tab": "next_tab",
    "previous tab": "previous_tab",
    "back": "back",
    "forward": "forward",
    "help": "help",
}
BUILTINS = {
    "cancel send": "hold",
    "recover draft": "recover",
    "main pane": "main",
    "focus main": "main",
    "focus main chat": "main",
    "focus main editor": "main",
    "return to main chat": "main",
    "go to main chat": "main",
    "goto main chat": "main",
    "switch to main window": "clarify",
}
STANDALONE = {
    "cancel": "cancel",
    "cancel all": "clear_field",
    "wait": "hold",
    "hold on": "hold",
    "send it": "send",
    "stop": "stopped",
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
    "make",
    "maximize",
    "minimize",
    "expand",
    "collapse",
    "new",
    "search",
    "find",
    "clear",
    "increase",
    "reduce",
    "widen",
    "shrink",
}
KEY_NAMES = {key.lower(): key for key in KEYS}
KEY_NAMES.update({d: "Arrow" + d.capitalize() for d in ("left", "right", "up", "down")})
KEY_NAMES.update({"return": "Enter", "esc": "Escape", "spacebar": "Space"})
KEY_NAMES.update({"plus": "Equal", "equals": "Equal", "zero": "0"})
MODS = {"control": "Ctrl", "ctrl": "Ctrl", "shift": "Shift", "alt": "Alt"}


def key_name(words):
    parts = words.split()
    parts = [p for p in parts[:-1] if p != "plus"] + parts[-1:]
    mods = set()
    while parts and parts[0] in MODS:
        mods.add(MODS[parts.pop(0)])
    base = KEY_NAMES.get("".join(parts))
    if base:
        return "+".join([m for m in MODIFIERS if m in mods] + [base])


def normalize(text):
    return " ".join(re.findall(r"[\w']+", text.casefold().replace("’", "'")))


def accepted_wake(words):
    wake = WAKE.fullmatch(words)
    if not wake or not wake[2] or wake[1] in ("iris", "irs"):
        return wake
    command = wake[2]
    if (
        command in ("off", "stop")
        or command.removeprefix("please ") in FIXED | {"help"}
        or NEW_TAB.fullmatch(command)
        or (
            wake[1] == "i risk"
            and command.split()[0] in STARTERS | {"dictate", "hide", "goto", "return"}
        )
    ):
        return wake
    return None


def recognize(transcript, corrections):
    words = normalize(transcript)
    wake = accepted_wake(words)
    command = wake[2] if wake else words

    if (
        command
        and command not in ("stop", "off")
        and not command.startswith("dictate ")
    ):
        command = corrections.get(command, command)
    return words, wake, command


def route(
    transcript,
    awake,
    alias=lambda phrase: None,
    pending=False,
    *,
    local=None,
    model_first=False,
):
    words, wake, command = local or recognize(transcript, {})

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
    if command == "stop":
        return result("stopped")
    if command == "dictate" or command.startswith("dictate "):
        prefix = re.match(
            r"^\W*(?:(?:hey\W+)?(?:iris|irs|i\W+risk)\W+)?dictate\b[,:.?!;]*\s*",
            transcript,
            re.IGNORECASE,
        )
        if prefix and transcript[prefix.end() :]:
            return result("insert", transcript[prefix.end() :])
    if pending:
        return result("reply", command)
    if wake and command.startswith("learn "):
        return result("learn", command[6:])
    if command in ("more help", "learned commands"):
        return result("help", command)
    if topic := re.fullmatch(
        r"(?:please )?help (?:on )?(voice|drafts|navigation|panes|replies|privacy|learned commands)",
        command,
    ):
        return result(
            "help",
            "learned commands" if topic[1] == "learned commands" else "more help",
        )
    if wake and command == "refresh":
        return result("refresh")
    if command.startswith("go "):
        target = command[3:].removeprefix("to ")
        if target in NAVIGATION:
            return result(NAVIGATION[target])
    if wake and command in NAVIGATION:
        return result(NAVIGATION[command])
    if command in ("please help", "show help"):
        return result("help")
    action = BUILTINS.get(command) or alias(command) or STANDALONE.get(command)
    if action:
        return result(action)
    verb, _, arg = command.partition(" ")
    switch = re.fullmatch(r"switch (?:from .+? )?to (?:the )?(.+)", command)
    if switch and not model_first:
        target = switch[1]
        if target in ("main chat", "main pane", "main editor"):
            return result("main")
        return result("switch", target)
    if command in ("down a bit", "up a bit"):
        return Result("scroll", transcript, command, scroll=scroll_step(command))
    if verb == "scroll" and (scroll := scroll_command(command)):
        return Result("scroll", transcript, command, scroll=scroll)
    if verb in ("press", "hit") and (key := key_name(arg)):
        return result("key", key)
    if model_first:
        # Keep exact shortcuts. Leave ordinary navigation and the
        # command/dictation distinction to the decision model.
        if verb in {"click", "hide", "close", "toggle"} and arg:
            return result(verb, arg)
        return result("boundary", command)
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


def match(name, rows, ambiguous=None):
    """Rows already filtered by compatible role. Never break a tie by DOM order."""
    target = normalize(name)
    if not target:
        return None
    candidates = [(row, normalize(row["name"])) for row in rows if row["name"]]

    def identity(row):
        return row.get("id", id(row))

    for test in (lambda n: n == target, lambda n: f" {target} " in f" {n} "):
        found = {identity(r): r for r, n in candidates if test(n)}
        if found:
            return next(iter(found.values())) if len(found) == 1 else ambiguous

    words = target.split()
    scores = {}
    for row, n in candidates:
        tokens = n.split()
        for i in range(len(tokens) - len(words) + 1):
            window = tokens[i : i + len(words)]
            # A changed word prefix or number can reverse meaning or change identity.
            if any(
                (a != b and (a.endswith(b) or b.endswith(a)))
                or re.findall(r"\d+", a) != re.findall(r"\d+", b)
                or SequenceMatcher(None, a, b).ratio() < 0.84
                for a, b in zip(words, window, strict=True)
            ):
                continue
            score = SequenceMatcher(None, target, " ".join(window)).ratio()
            key = identity(row)
            if score > scores.get(key, (0, None))[0]:
                scores[key] = (score, row)
    ranked = sorted(scores.values(), key=lambda pair: pair[0], reverse=True)
    if not ranked or ranked[0][0] < 0.84:
        return None
    if len(ranked) > 1 and ranked[0][0] - ranked[1][0] < 0.1:
        return ambiguous
    return ranked[0][1]


def scroll_step(words, *, full=False):
    size = r"a (?:bit|little(?: bit)?|lot)"
    prefix = r"scroll (?:the )?(?:(?P<pane>.+?) )??" if full else r"(?:go )?"
    step = re.fullmatch(
        prefix + rf"(?P<move>(?:up|down)(?: {size})?|{size} (?:up|down))", words
    )
    if step:
        move = step["move"].split()
        direction = "up" if "up" in move else "down"
        amount = 2.4 if "lot" in move else 0.2 if "a" in move else 0.8
        return Scroll(step.groupdict().get("pane") or "", direction, amount)


def scroll_command(words):
    if pane := re.fullmatch(r"scroll (?:the )?((?:right|left|middle) pane)", words):
        return Scroll(pane[1])
    found = re.fullmatch(
        r"scroll (?:the )?(?:(.+?) )??(?:to (?:the )?)?(top|bottom)", words
    )
    if found:
        return Scroll(found[1] or "", found[2])
    return scroll_step(words, full=True)


def scroll_followup(words, previous):
    if words in ("more", "again"):
        return previous
    if words in ("left pane", "middle pane", "right pane"):
        return Scroll(words)
    if words in ("top", "bottom", "page up", "page down"):
        return Scroll(direction=words.split()[-1])
    return scroll_step(words)


def scroll_target(name, rows):
    if not name:
        return max(rows, key=lambda row: row["area"], default=None)

    def exact(label):
        return [row for row in rows if label in map(normalize, row["names"])]

    matches = exact(name)
    if not matches:
        name = re.sub(r" (?:pane|panel|column|conversation)$", "", name)
        matches = exact(name)
    if not matches:
        position = re.fullmatch(r"(left|right|middle|center)(?: hand)?", name)
        if position:
            side = "middle" if position[1] == "center" else position[1]
            return max(
                (r for r in rows if r["side"] == side),
                key=lambda row: row["area"],
                default=None,
            )
        else:
            matches = [
                r
                for r in rows
                if any(f" {name} " in f" {normalize(n)} " for n in r["names"])
            ]
    if len(matches) == 1:
        return matches[0]
