"""Local listening controls. Only the matching copy is normalized."""

import re
from dataclasses import dataclass

WAKE = re.compile(r"(?:hey )?(iris|irs|virus|hirus|irish|iris's|aris)(?: (.+))?")
# Keep RC2's restricted aliases for known commands at the M1 handoff.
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
)


@dataclass(frozen=True)
class Result:
    state: str
    transcript: str
    command: str = ""


def route(transcript, awake):
    words = " ".join(re.findall(r"[\w']+", transcript.lower().replace("’", "'")))
    wake = WAKE.fullmatch(words)
    command = wake[2] if wake else words
    if re.fullmatch(r"[ia]ris(?:off|loff|lov)", words) or (
        wake and command in ("off", "stop")
    ):
        return Result("standby", transcript)
    if not awake and not wake:
        return None
    if words == "iris on" or (wake and not command):
        return Result("listening", transcript)
    if words == "stop":
        return Result("stopped", transcript)
    lookup = command.removeprefix("please ")
    if lookup == "help":
        return Result("help", transcript)
    # Recognition variants are not general-purpose addresses in RC2.
    if (
        wake
        and wake[1] not in ("iris", "irs")
        and lookup not in FIXED
        and not NEW_TAB.fullmatch(lookup)
    ):
        if not awake:
            return None
        command = words
    return Result("unsupported", transcript, command)
