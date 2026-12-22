"""Advisory wording for an already approved, direct command.

The caller owns intent selection, verification, conflicts and storage. Pass the
canonical command including its arguments, never an unmatched transcript as the
command. No model output is interpreted as an action.
"""

import re

import haiku


_PROMPT = """Suggest up to three short equivalent spoken commands for the single request.
Keep the exact action, direction and object. Copy <destination> literally if
present. Do not add steps, permissions or conditions. Return one JSON array
containing one array of three strings. Use empty strings for missing ideas."""

# Closed sets keep the model and the original utterance under the same rules.
_FIXED = {
    "next tab": ("switch to the next tab", "go to the next tab", "tab forward"),
    "previous tab": ("switch to the previous tab", "go to the previous tab", "tab back"),
    "scroll up": ("scroll the page up", "scroll up the page"),
    "scroll down": ("scroll the page down", "scroll down the page"),
}
_SLOT = "<destination>"
_NAVIGATION = re.compile(r"(open|show|switch to) ([a-z]+(?: [a-z]+){0,3})")
# Decline ambiguous destinations even on an approved route. In particular,
# changing the prefix must never produce a browser control like "show links".
_RESERVED = frozenset("""
    tab tabs window windows links list hints help popup dictation dictate type write
    draft cancel stop off yes no confirm approve allow submit send post save
    delete remove clear close discard erase purchase buy pay
    not never dont without except and or then also before after plus
    all every any always everything next previous last first up down back forward
    top bottom start end beginning me control controls button buttons pane panes panel panels
    this that these those it second third fourth fifth sixth seventh eighth ninth tenth
    current selected highlighted other another same here there more recent latest
    one two three four five six seven eight nine ten
    publish reset payment checkout deploy logout signout out signin login sign log
    accept authorize destroy merge order apply upload download install execute run
    archive unsubscribe revoke grant share reject enable disable block report invite
    create new edit update commit push transfer deny disconnect uninstall add join subscribe
""".split())


def _words(text):
    return " ".join(text.lower().split())


def _templates(command):
    """Return only generic wording and keep the destination separate."""
    if command in _FIXED:
        return command, _FIXED[command], ""
    match = _NAVIGATION.fullmatch(command)
    if not match:
        return None
    verb, destination = match.groups()
    if destination == "the" or _RESERVED.intersection(destination.split()):
        return None
    request = f"{verb} {_SLOT}"
    alternatives = tuple(
        f"{prefix} {_SLOT}" for prefix in
        ("open", "show", "switch to", "go to", "take me to", "view", "display")
        if prefix != verb
    )
    return request, alternatives, destination


def candidate(phrase: str) -> bool:
    """Recognize possible extra wording without reading storage or calling Haiku."""
    if any(phrase in options for options in _FIXED.values()):
        return True
    match = re.fullmatch(r"(?:go to|take me to|view|display) (.+)", phrase)
    return bool(match and equivalent("open " + match[1], phrase))


def equivalent(command: str, spoken: str) -> bool:
    """After verified success, check the normalized speech phrase, not the raw transcript."""
    templates = _templates(_words(command))
    if not templates:
        return False
    _, alternatives, destination = templates
    phrase = _words(spoken)
    return any(phrase == option.replace(_SLOT, destination) for option in alternatives)


def identify(command: str, spoken: str) -> bool:
    """Ask once about a locally matched pair. Only generic templates leave Iris."""
    if not candidate(spoken) or not equivalent(command, spoken):
        return False
    request, alternatives, destination = _templates(command)
    wording = next(option for option in alternatives
                   if option.replace(_SLOT, destination) == spoken)
    prompt = (
        "Does the spoken request mean exactly " + request +
        f'? Preserve direction, object and destination. Return [["match", "{request}", ""]] '
        'if certain, otherwise [["decline", "", ""]].'
    )
    try:
        return haiku.interpret(None, [wording], prompt=prompt, report=False) == [
            ["match", request, ""]
        ]
    except haiku.HaikuError:
        return False


def suggest(command: str) -> list[str]:
    """Ask once for wording. Unsupported commands and Haiku failures yield []."""
    templates = _templates(_words(command))
    if not templates:
        return []
    request, alternatives, destination = templates
    try:
        prompt = _PROMPT + "\nChoose the most natural alternatives from " + ", ".join(alternatives)
        [ideas] = haiku.interpret(None, [request], prompt=prompt, report=False)
    except haiku.HaikuError:
        return []

    phrases = []
    for idea in ideas:
        template = _words(idea)
        if template in alternatives:
            phrase = template.replace(_SLOT, destination)
            if phrase not in phrases:
                phrases.append(phrase)
    return phrases
