"""Session-only interaction summaries. The controller owns access under its lock."""

from collections import deque
from copy import deepcopy
from dataclasses import dataclass, field

DEFAULT_LENGTH = 20
MAX_LENGTH = 100
MAX_EVENTS = 100


@dataclass(eq=False, repr=False)
class Turn:
    scope: str
    transcript: str
    events: deque = field(default_factory=lambda: deque(maxlen=MAX_EVENTS))


class History:
    def __init__(self, disabled, safe):
        self.disabled = disabled
        self.safe = safe
        self.turns = deque(maxlen=DEFAULT_LENGTH)

    def resize(self, length):
        """Zero clears memory and disables collection."""
        if type(length) is int and 0 <= length <= MAX_LENGTH:
            self.turns = deque(self.turns, maxlen=length)

    def exclude(self, scope):
        """Forget a newly excluded site even if it is later re-enabled."""
        self.turns = deque(
            (turn for turn in self.turns if turn.scope != scope),
            maxlen=self.turns.maxlen,
        )

    def _text(self, text):
        return isinstance(text, str) and len(text) <= 4096 and self.safe(text)

    def begin(self, transcript, view):
        """Call once per utterance, including replies. Only capture supplies privacy."""
        scope = view.get("scope")
        if (
            not self.turns.maxlen
            or not scope
            or view.get("private") is not False
            or self.disabled(scope)
            or not self._text(transcript)
        ):
            return None
        turn = Turn(scope, transcript)
        self.turns.append(turn)
        return turn

    def record(
        self, turn, tool, detail="", *, target=None, status="attempted", effect=""
    ):
        """Use short text summaries, never serialized tool inputs or observations."""
        if turn not in self.turns or self.disabled(turn.scope):
            return
        event = {"tool": tool, "status": status}
        if tool in ("observe", "screenshot"):
            # The result itself belongs only to the current request.
            detail = effect = ""
            target = None
        if detail:
            event["detail"] = detail
        if effect:
            event["effect"] = effect
        if not all(map(self._text, event.values())):
            return
        if target:
            # Project only the durable fields from a browser step, never the row.
            if not isinstance(target, dict):
                return
            step = {
                key: target[key] for key in ("role", "label", "region") if key in target
            }
            context = target.get("context", [])
            if not isinstance(context, list) or len(context) > 2:
                return
            if not all(map(self._text, [*step.values(), *context])):
                return
            if context:
                step["context"] = context.copy()
            if step:
                event["target"] = step
        event["verified"] = status in ("changed", "satisfied", "inserted", "verified")
        turn.events.append(event)

    def recent(self, *, exclude=None):
        """Return detached JSON data for an independently permitted cloud request."""
        result = []
        for turn in self.turns:
            if (
                turn is exclude
                or self.disabled(turn.scope)
                or not self._text(turn.transcript)
            ):
                continue
            events = [event for event in turn.events if self.safe(event)]
            result.append({"user": turn.transcript, "events": deepcopy(events)})
        return result
