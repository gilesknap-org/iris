"""Validate one Haiku tool at a time. All browser work goes via Session."""

import math
import re

import haiku
from routing import key_name, normalize
from virtual_keyboard import risky_key

NUMBERS = (
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
)
ORDINALS = (
    "first",
    "second",
    "third",
    "fourth",
    "fifth",
    "sixth",
    "seventh",
    "eighth",
    "ninth",
    "tenth",
)


def number(reply):
    word = re.sub(r"^(?:switch to )?(?:number )?", "", normalize(reply))
    for index, pair in enumerate(zip(NUMBERS, ORDINALS, strict=True)):
        if word in pair or word == str(index + 1):
            return index
    return None


def check(ok, message="Invalid Haiku request. Nothing further attempted."):
    if not ok:
        raise haiku.Failure(message)


def validate(action, rows, keys):
    op, args = action["operation"], action["args"]

    def number(value):
        return type(value) in (int, float) and math.isfinite(value)

    if op == "resize":
        check({"target"} < args.keys() <= {"target", "width", "height"})
        check(all(number(v) and v > 0 for k, v in args.items() if k != "target"))
    else:
        check(
            op in haiku.OPERATIONS and set(args) == set(haiku.OPERATIONS[op].split(","))
        )
    if op == "run":
        check(args["command_id"] in haiku.COMMANDS)
    elif op == "press":
        check(
            keys and isinstance(args["key"], str) and key_name(normalize(args["key"]))
        )
    else:
        if op in ("move", "drag"):
            for key, point in args.items():
                check(
                    isinstance(point, dict)
                    and set(point)
                    == ({"x", "y"} if key == "to" else {"x", "y", "target"})
                )
                check(number(point["x"]) and number(point["y"]))
            target = args["point" if op == "move" else "from"]["target"]
        else:
            target = args.get("target", args.get("field", args.get("region")))
        check(
            target in rows and op in rows[target]["operations"],
            "Unavailable or stale target.",
        )
        if op == "scroll":
            check(
                all(
                    type(args[k]) in (int, float) and math.isfinite(args[k])
                    for k in ("dx", "dy")
                )
            )
        if op == "set_state":
            check(type(args["state"]) is bool)
        if op == "type":
            check(isinstance(args["text"], str) and 0 < len(args["text"]) <= 4000)
        return target
    return None


def run(session, speech, capture):
    scope = capture.get("scope")
    if not scope:
        return "Page changed or unavailable. Say Recover draft."
    if (
        capture.get("private", True)
        or session.store.disabled(scope)
        or not haiku.safe(speech)
    ):
        return "Private or sensitive request. Kept local."
    keys = session.keyboard is not None
    view = haiku.snapshot((yield {"op": "observe"}))
    conversation = haiku.Conversation(speech, view, keys, session.transport)
    result = selected = None
    changed = False
    refused = {"status": "Screenshot unavailable. Use observe."}
    for _ in range(12):
        rows = {row["id"]: row for row in view["rows"]}
        check(
            (yield {"op": "cloudCheck"}).get("ok")
            and not session.store.disabled(scope),
            "Page unavailable or private.",
        )
        if result and "image" in result and not session.store.screenshots:
            result = refused
        name, data = yield {
            "op": "network",
            "conversation": conversation,
            "result": result,
        }
        if name == "screenshot":
            result = refused
            if session.store.screenshots and not session.store.disabled(scope):
                result = (
                    yield {"op": "screenshot", "scope": scope, "view": view["view"]}
                ) or refused
            continue
        if name == "dictate":
            return None
        if name == "complete":
            check(
                (yield {"op": "cloudCheck"}).get("ok")
                and not session.store.disabled(scope),
                "Page unavailable or private.",
            )
            disposition, _ = yield {
                "op": "network",
                "conversation": haiku.FinalCheck(
                    data["message"], session.transport, changed
                ),
                "result": None,
            }
            if disposition == "routine":
                session.pending_speech = None
                return "Action verified"
            if disposition == "waiting":
                name, data = "ask", {"question": data["message"]}
        if name == "complete":
            check(
                (yield {"op": "notice", "text": data["message"], "final": True}).get(
                    "ok"
                ),
                "Answer unavailable on this page.",
            )
            session.pending_speech = None
            return "Answer shown"
        if name == "observe":
            view = haiku.snapshot((yield {"op": "observe"}))
            if selected:
                selected = view.get("selected")
                check(
                    selected and any(row["id"] == selected for row in view["rows"]),
                    "Choice disappeared or changed.",
                )
            result = view
            continue
        if name == "ask":
            ids = data.get("choices", [])
            if ids:
                check(
                    2 <= len(ids) <= 10
                    and len(set(ids)) == len(ids)
                    and all(i in rows and rows[i]["operations"] for i in ids)
                )
            shown = yield {"op": "notice", "text": data["question"], "ids": ids}
            check(shown.get("ok"), "Question targets changed. Try again.")
            ids = shown["ids"]
            reply = yield {
                "op": "reply",
                "question": "Haiku is listening. Say Back to dismiss.",
                "natural": True,
            }
            index = number(reply) if ids else None
            if index is not None:
                check(index < len(ids), "No such choice.")
                selected = ids[index]
                check(
                    (yield {"op": "validate", "id": selected}).get("ok"),
                    "Choice disappeared or changed.",
                )
                result = {"choice": selected}
            else:
                check(haiku.safe(reply), "Sensitive reply withheld locally.")
                result = {"answer": reply}
            yield {"op": "dismiss"}
            continue
        target = validate(data, rows, keys)
        if selected:
            check(target == selected, "Choice changed. Try again.")
            selected = None
        op, args = data["operation"], data["args"]
        if op == "run":
            if data.get("confirm"):
                answer = yield {
                    "op": "reply",
                    "question": haiku.COMMANDS[args["command_id"]]
                    + "? Say Yes or Cancel.",
                }
                if answer not in ("yes", "okay", "ok"):
                    return "Cancelled"
            session.pending_speech = None
            receipt = yield {"op": args["command_id"], "model": True}
            return receipt.get("note", "Navigation outcome unknown. Check the page.")
        if op == "press":
            key = key_name(normalize(args["key"]))
            action = {
                "op": "key",
                "key": key,
                "mode": "key",
                "model": True,
                "review": data.get("confirm", False) or risky_key(key),
            }
        else:
            action = {
                "op": "modelAct",
                "operation": op,
                "args": args,
                "review": data.get("confirm", False),
            }
        pending = session.pending_speech
        session.pending_speech = None
        receipt = yield action
        confirmed = receipt.get("confirm", False)
        if confirmed:
            session.pending_speech = pending
            answer = yield {
                "op": "reply",
                "question": "Review the highlighted action. Say Yes or Cancel.",
            }
            if answer not in ("yes", "ok", "okay"):
                return "Cancelled"
            session.pending_speech = None
            receipt = yield {**action, "confirmed": True}
        if op == "press" and receipt.get("expires"):
            check(
                session.keyboard.press(
                    {"key": key, "expires": receipt["expires"], "confirmed": confirmed}
                )
                == "pressed",
                "Key delivery uncertain.",
            )
            receipt = yield {"op": "effect", "model": True}
            if receipt.get("changed"):
                receipt = {"status": "changed", "effect": "Focus or content changed"}
        check(
            receipt.get("status") in ("changed", "satisfied", "no_effect"),
            "Action outcome uncertain. Check the page before retrying.",
        )
        changed = receipt["status"] == "changed"
        if receipt["status"] == "no_effect":
            session.pending_speech = pending
        result = receipt
        if data.get("return_dom"):
            view = haiku.snapshot((yield {"op": "observe"}))
            result = {**result, **view}
    return "Stopped after 12 tool calls. Check the page."
