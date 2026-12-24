"""Validate one Haiku tool at a time. All browser work goes via Session."""

import math
import re

import haiku
from routing import key_name, normalize, recognize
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


def check(
    ok,
    message="Invalid Haiku request. Nothing further attempted.",
    *,
    code="validation",
):
    if not ok:
        raise haiku.Failure(message, code)


def validate(action, rows, keys):
    op, args = action["operation"], action["args"]

    def number(value):
        return type(value) in (int, float) and math.isfinite(value)

    check(op in haiku.OPERATIONS, code="unknown_operation")
    if op == "resize":
        check(
            {"target"} < args.keys() <= {"target", "width", "height"},
            code="resize_fields",
        )
        check(
            all(number(v) and v > 0 for k, v in args.items() if k != "target"),
            code="resize_size",
        )
    else:
        check(
            set(args) == set(haiku.OPERATIONS[op].split(",")),
            code="operation_fields",
        )
    if op == "run":
        check(args["command_id"] in haiku.COMMANDS, code="command_id")
    elif op == "press":
        check(
            keys and isinstance(args["key"], str) and key_name(normalize(args["key"])),
            code="key",
        )
    else:
        if op in ("move", "drag"):
            for key, point in args.items():
                check(
                    isinstance(point, dict)
                    and set(point)
                    == ({"x", "y"} if key == "to" else {"x", "y", "target"}),
                    code="point_fields",
                )
                check(number(point["x"]) and number(point["y"]), code="coordinates")
            target = args["point" if op == "move" else "from"]["target"]
        else:
            target = args.get("target", args.get("field", args.get("region")))
        check(
            isinstance(target, str) and target in rows,
            "No matching control found. Nothing was clicked.",
            code="unknown_target",
        )
        check(
            op in rows[target]["operations"],
            "No control supports that action at this target. Nothing was clicked.",
            code="unsupported_operation",
        )
        if op == "scroll":
            check(
                all(
                    type(args[k]) in (int, float) and math.isfinite(args[k])
                    for k in ("dx", "dy")
                ),
                code="scroll_delta",
            )
        if op == "set_state":
            check(type(args["state"]) is bool, code="state_boolean")
        if op == "type":
            check(
                isinstance(args["text"], str) and 0 < len(args["text"]) <= 4000,
                code="text_length",
            )
        return target
    return None


def allowed(session, speech, capture):
    return (
        not capture.get("private", True)
        and not session.store.disabled(capture["scope"])
        and haiku.safe(speech)
    )


def run(session, speech, capture, *, closing=False, unfocused=False):
    scope = capture.get("scope")
    if not scope:
        return "Page changed or unavailable. Say Recover draft."
    if not allowed(session, speech, capture):
        return "Private or sensitive request. Kept local."
    keys = session.keyboard is not None
    view = haiku.snapshot((yield {"op": "observe"}))
    conversation = haiku.Conversation(
        speech, view, keys, session.transport, unfocused=unfocused
    )
    result = selected = None
    retried = False
    dispatched = set()
    _, _, heard = recognize(speech, session.store.corrections)
    # Clicks a learned command can repeat, or None once anything else happens.
    steps, repeatable = [], False
    refused = {"status": "Screenshot unavailable. Use observe."}
    for _ in range(12):
        rows = {row["id"]: row for row in view["rows"] if "id" in row}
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
        # A malformed direct repeat request still owns the next utterance.
        # Otherwise a spoken reply could become an auto-sent draft.
        if name in ("answer", "complete") and re.match(
            r"^(?:please )?(?:repeat\b|say .+ again\b|confirm\b|"
            r"(?:which|what|where|when|who|how|would|could|can|do|did|are|is|should|shall)\b.*\?)",
            data.get("message", "").strip(),
            re.IGNORECASE,
        ):
            name, data = "ask", {"question": data["message"]}
        if name == "complete":
            session.pending_speech = None
            if steps and repeatable:
                session.propose(scope, heard, steps)
            return ""
        if name == "fail":
            return {
                "missing": "I couldn’t find that.",
                "unsupported": "I can’t do that.",
                "blocked": "That’s blocked.",
            }.get(data["reason"], "I can’t do that.")
        if name == "answer":
            check(data["message"].strip(), "No answer available.")
            check(
                (yield {"op": "notice", "text": data["message"], "final": True}).get(
                    "ok"
                ),
                "Answer unavailable on this page.",
            )
            session.pending_speech = None
            return "Answer shown"
        if name == "observe":
            if "inspect" in data and data["inspect"] not in rows:
                data = {}
            view = haiku.snapshot((yield {"op": "observe", **data}))
            if selected:
                selected = view.get("selected")
                check(
                    selected and any(row.get("id") == selected for row in view["rows"]),
                    "Choice disappeared or changed.",
                )
            result = view
            continue
        if name == "act":
            try:
                target = validate(data, rows, keys)
            except haiku.Failure as exc:
                if (
                    retried
                    or selected
                    or exc.code
                    not in (
                        "unknown_target",
                        "unsupported_operation",
                        "unknown_operation",
                        "operation_fields",
                        "state_boolean",
                    )
                ):
                    raise
                # Only retry malformed proposals rejected before dispatch.
                retried = True
                session.trace[-1] += " rejected:" + exc.code
                result = {
                    "status": "Not executed. Check operation and argument fields against the act schema, then correct the request.",
                    "validation": exc.code,
                }
                if exc.code in ("unknown_target", "unsupported_operation"):
                    view = haiku.snapshot((yield {"op": "observe"}))
                    result.update(view)
                    result["status"] = (
                        "Not executed. Choose a fresh ID and one of its listed operations. Use focus for editors."
                    )
                continue
        if name == "ask":
            ids = data.get("choices", [])
            # Overheard speech must not open a question that takes the next
            # words, unless it matched several controls that can be clicked.
            if ids or unfocused:
                check(2 <= len(ids) <= 10, code="choice_count")
                check(
                    all(isinstance(i, str) for i in ids) and len(set(ids)) == len(ids),
                    code="choice_ids",
                )
                check(
                    all(i in rows and rows[i]["operations"] for i in ids),
                    code="choice_target",
                )
                check(
                    not unfocused or all("click" in rows[i]["operations"] for i in ids),
                    code="choice_control",
                )
            question = (
                "Which do you want? Say “number” followed by your choice."
                if ids
                else data["question"]
            )
            if re.search(r"\bv\d+e\d+\b", question):
                question = "Which item do you mean? Say its name."
            original_ids = None
            while True:
                shown = yield {
                    "op": "notice",
                    "text": f"Heard “{heard}”.\n{question}",
                    "ids": ids,
                }
                check(shown.get("ok"), "Question targets changed. Try again.")
                ids = shown["ids"]
                check(
                    original_ids is None or ids == original_ids,
                    "Choices changed. Try again.",
                )
                original_ids = ids
                reply = yield {
                    "op": "reply",
                    "question": "Say Back to dismiss.",
                    "natural": True,
                }
                _, _, choice = recognize(reply, session.store.corrections)
                if not ids or choice != "free":
                    break
                question = "I heard “free”. Say “number” followed by your choice."
            index = number(choice) if ids else None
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
            conversation.clarified = True
            yield {"op": "dismiss"}
            continue
        if selected:
            check(target == selected, "Choice changed. Try again.")
            selected = None
        op, args = data["operation"], data["args"]
        if op in ("click", "set_state"):
            # IDs change on every observation, including a redraw of the same button.
            row = rows[target]
            control = (row["role"], normalize(row["label"]))
            if control in dispatched:
                return ""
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
                "closing": closing,
                "args": args,
                "review": data.get("confirm", False),
                "more": data.get("return_dom", False) and not data.get("final_click"),
                "temporary": data.get("temporary", False),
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
            return ""
        status = receipt.get("status")
        check(
            status in ("dispatched", "changed", "satisfied", "no_effect"),
            "Action delivery uncertain. Check the page before retrying.",
            code="action_uncertain",
        )
        step = receipt.pop("step", None)
        repeatable = data.get("repeatable", False)
        if steps is not None:
            steps = [*steps, step] if step else None
        if status == "no_effect":
            session.pending_speech = pending
        elif op in ("click", "set_state"):
            if (
                confirmed
                or data.get("final_click")
                or re.match(
                    r"^(send|submit|delete|duplicate)\b", normalize(row["label"])
                )
            ):
                if steps and repeatable:
                    session.propose(scope, heard, steps)
                return ""
            dispatched.add(control)
        result = receipt
        if data.get("return_dom") or op in ("type", "focus", "scroll"):
            view = haiku.snapshot((yield {"op": "observe"}))
            result = {**result, **view}
    return "Stopped after 12 tool calls. Check the page."
