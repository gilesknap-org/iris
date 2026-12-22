"""Ordinary speech dispatch after Chrome's active prompts and draft controls."""

import re


LOCAL_REPLY = re.compile(
    r"wait|hold on|cancel( all| send)?|send it|back|close|escape|yes|no|never mind|nevermind|"
    r"(?:number |option )?(?:[0-9]+|one|two|three|four|five|six|seven|eight|nine|ten)"
)
HISTORY = re.compile(r"(?:go )?(back|forward)")
NEW_TAB = re.compile(r"(?:(?:can|could) you (?:please )?)?open (?:a )?new (?:browser )?tab(?: |$)")
# Missing preferred or blocked editors must explain the failure, never navigate.
DICTATION_MODES = ("editable", "preferred", "missing", "sole", "blocked")


def local_alias(words):
    return bool(HISTORY.fullmatch(words) or LOCAL_REPLY.fullmatch(words))


def dispatch(transcript, phrase="", command="", *, addressed=False, alias=""):
    """Return ordered alternatives for Chrome's shortcut and editor observations.

    Recognition can finish before captureEditor. Send both possibilities with
    the transcript so no editor data or second request has to cross the port.
    """
    plan = []
    if alias and local_alias(alias):
        # Chrome also recognizes shortcuts and hint pairs in its own grammar.
        phrase = alias
        addressed = True
    # A late destination reply cannot become a standalone model question.
    if addressed and (phrase.startswith("i mean ") or phrase == "that was wrong"):
        return [{"action": "unmatched"}]
    if direction := HISTORY.fullmatch(phrase):
        return [{"action": "browser", "direction": direction[1]}]
    if NEW_TAB.match(phrase):
        return [{"action": "browser"}]
    if addressed and command in ("close popup", "close pop up"):
        return [{"action": "dismiss"}]
    if command == "help" or (addressed and command == "show links"):
        return [navigation_plan(command, local_on_learned_miss=not addressed)]
    if addressed and command in ("dictate here", "clear dictation target"):
        return [{"action": "preference"}]
    if phrase:
        plan.append({"action": "shortcut", "whenShortcut": True})

    # Explicit address admits unfamiliar wording without a second command
    # grammar. Literal speech and standalone prompt controls remain local.
    if addressed and not alias and phrase and not command and not (
        re.match(r"dictate\b", phrase) or LOCAL_REPLY.fullmatch(phrase)
    ):
        command = phrase
    browser = browser_command(command)
    focus = re.fullmatch(r"(?:set focus (?:to|on)|focus(?: on)?) (?:the )?(.+)", command)
    if focus and (addressed or browser):
        plan.append({"action": "focus", "label": focus[1]})
    elif not command:
        plan.append({"action": "dictate" if transcript and not addressed else "unmatched"})
    else:
        if not addressed and not browser:
            plan.append({"action": "dictate", "modes": DICTATION_MODES})
        plan.append(navigation_plan(command, local_on_learned_miss=not addressed and not browser))
    route = plan[-1]
    if (addressed and not alias and phrase and route["action"] in ("navigate", "focus")
            and not route.get("scope") and not route.get("tabOffset")
            and command not in ("scroll up", "scroll down", "scroll to top", "scroll to bottom")):
        route["lookupPhrase"] = True
    return plan


def navigation_plan(command, *, local_on_learned_miss):
    """Select one navigation path before Chrome observes the live tab."""
    plan = {"action": "navigate", "localOnLearnedMiss": local_on_learned_miss}
    if command in ("next tab", "previous tab"):
        plan["tabOffset"] = 1 if command == "next tab" else -1
    elif scope := list_scope(command):
        plan["scope"] = scope
    elif command != "show links":
        destination = re.fullmatch(r"(?:open|show|switch to) (?:the )?(.+)", command)
        if destination:
            plan["lookupIntent"] = destination[1]
    return plan


def list_scope(command):
    if match := re.fullmatch(
        r"(?:can you |could you )?(?:list|(?:give me|show(?: me)?) (?:a |the )?list of) "
        r"(?:the )?(?:visible )?(.+)", command,
    ):
        return re.sub(
            r" (?:that )?i (?:can|could) (?:switch to|open|go to|navigate to|choose from|select)$",
            "", match[1],
        )
    if match := re.fullmatch(
        r"(?:can you |could you )?show (?:me )?(?:the |a )?(?:visible )?(.+) list", command,
    ):
        # Match a singular list name to a plural region or role.
        return match[1] if match[1].endswith("s") else match[1] + "s"


def browser_command(command):
    """Commands that take precedence even with a captured editor."""
    if re.match(r"(?:set focus (?:to|on)|switch \w+ to) ", command, re.ASCII):
        return True
    if re.fullmatch(
        r"add .+ (?:panel|pane) to .+ (?:panel|pane)|(next|previous) [a-z]+|"
        r"scroll (?:up|down|to top|to bottom)|(?:the )?(?:first|second|third|fourth|fifth)(?: one)?",
        command,
    ):
        return True
    return bool(
        re.match(r"(?:open|click|select|focus|turn on|turn off|switch to|go to|jump to|take me to|expand|toggle) ", command)
        # Preserve the bare editor boundary. Addressed requests bypass it.
        and len(command.split(" ")) <= 10
        and not re.search(r"\b(and|then|because|explain|implement|fix|write|change)\b", command, re.ASCII)
    )
