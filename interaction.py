"""Local speech controls, interpreted only by the interaction that owns the turn."""

import re

DRAFT_ACTIONS = {
    "wait": "hold",
    "hold on": "hold",
    "cancel send": "hold",
    "cancel": "erase",
    "cancel all": "clear",
    "send it": "explicit",
}


def interaction(transcript, *, phrase=None, draft="", aliasPhrase="", addressed=False, **_):
    """Send only applicable controls. Chrome checks prompt identity and deadlines."""
    controls = {}
    # Confirmation and teaching require the full utterance. Never accept a
    # stripped wake word, "please" prefix or explicit dictation as approval.
    if phrase or draft:
        reply = re.sub(r"[.!?]+$", "", transcript.strip().lower())
        if reply in ("yes", "no", "cancel", "back"):
            controls["confirm"] = reply == "yes"
        if reply in ("yes", "no", "done", "cancel"):
            controls["teach"] = reply
    elif transcript == "" and phrase == "":
        controls["noise"] = True

    word = aliasPhrase or phrase or draft
    if addressed and not aliasPhrase and word == "that was wrong":
        controls["correct"] = True
    if addressed and not aliasPhrase and word.startswith("i mean "):
        answer = word.removeprefix("i mean ")
        if (len(answer) <= 80 and len(answer.split()) <= 10
                and answer not in DRAFT_ACTIONS and answer not in ("yes", "no", "back", "done")):
            controls["destination"] = answer
    if word in ("cancel", "back", "never mind", "nevermind", "stop"):
        controls["cancelChoice"] = True
    if word in ("back", "cancel", "escape"):
        controls["cancelHint"] = True

    if draft:
        controls["draft"] = DRAFT_ACTIONS[draft]
    elif word in ("press enter", "hit enter"):
        controls["draft"] = "now"
    elif (addressed or aliasPhrase) and DRAFT_ACTIONS.get(word) == "hold":
        controls["draft"] = "holdInterrupted"
    return controls
