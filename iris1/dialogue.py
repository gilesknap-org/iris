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
        capture.get("private") is False
        and bool(capture.get("scope"))
        and not session.store.disabled(capture["scope"])
        and haiku.safe(speech)
    )


YES = ("yes", "ok", "okay")


def ask(session, data, rows, heard):
    selected = None
    ids = data.get("choices", [])
    if ids:
        check(2 <= len(ids) <= 10, code="choice_count")
        check(
            all(isinstance(i, str) for i in ids) and len(set(ids)) == len(ids),
            code="choice_ids",
        )
        check(
            all(i in rows and rows[i]["operations"] for i in ids),
            code="choice_target",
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
        session.history.record(session.turn, "ask", question, status="shown")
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
        session.history.record(
            session.turn, "choice", target=rows[selected], status="selected"
        )
        result = {"choice": selected}
    else:
        check(haiku.safe(reply), "Sensitive reply withheld locally.")
        result = {"answer": reply}
    yield {"op": "dismiss"}
    return result, selected


def control(step):
    # Observation IDs change even when the same button is redrawn.
    return step["role"], normalize(step["label"])


def command(session, scope, tool, data, dispatched):
    library = session.commands
    if tool == "list_commands":
        return {
            "commands": [
                item for item in library.list_commands(scope) if haiku.safe(item)
            ]
        }
    name = data["name"]
    existing = library.get_command(scope, name)
    if not existing and tool != "remember":
        return {"error": "Command not found."}
    if tool == "get_command":
        check(haiku.safe(existing), "Sensitive command withheld locally.")
        return {"command": existing}
    if tool == "run_command":
        bound = library.bind(scope, **data)
        if not bound:
            return {"error": "Check command arguments."}
        steps = bound["steps"]
        check(haiku.safe(steps), "Sensitive command withheld locally.")
        check(
            not any(control(step) in dispatched for step in steps),
            "Command would repeat an earlier action.",
        )
        return {"steps": steps}

    if existing:
        if tool == "rename_command":
            question = f"Rename “{name}” to “{data['new_name']}”?"
        elif tool == "forget_command":
            question = f"Forget “{name}”?"
        else:
            question = f"Replace “{name}”?"
        # Only the bound document receives the name, in its closed notice.
        shown = yield {"op": "notice", "text": question + " Say Yes or Cancel."}
        check(shown.get("ok"), "Command confirmation unavailable.")
        reply = yield {
            "op": "reply",
            "question": "Review the command. Say Yes or Cancel.",
        }
        yield {"op": "dismiss"}
        check(reply in YES, "Cancelled")
        check(
            (yield {"op": "cloudCheck"}).get("ok")
            and not session.store.disabled(scope)
            and library.get_command(scope, name) == existing,
            "Page or command changed. Try again.",
        )
    if tool == "remember":
        library.remember(scope, **data)
        status = "saved"
    elif tool == "rename_command":
        library.rename_command(scope, **data)
        status = "renamed"
    else:
        check(tool == "forget_command")
        library.forget_command(scope, name)
        status = "forgotten"
    session.pending_speech = None
    return {"status": status}


def act(session, data, closing):
    op, args = data["operation"], data["args"]
    if op == "run":
        if data.get("confirm"):
            answer = yield {
                "op": "reply",
                "question": haiku.COMMANDS[args["command_id"]] + "? Say Yes or Cancel.",
            }
            check(answer in YES, "Cancelled")
        session.pending_speech = None
        receipt = yield {"op": args["command_id"], "model": True}
        return {
            "status": "requested" if receipt.get("note") else "unknown",
            "note": receipt.get("note", "Navigation outcome unknown. Check the page."),
        }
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
            "more": True,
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
        check(answer in YES, "Cancelled")
        session.pending_speech = None
        receipt = yield {**action, "confirmed": True}
    if op == "press":
        check(
            receipt.get("expires")
            and session.keyboard.press(
                {"key": key, "expires": receipt["expires"], "confirmed": confirmed}
            )
            == "pressed",
            "Key delivery uncertain.",
        )
        return {"status": "dispatched"}
    status = receipt.get("status")
    check(
        status in ("dispatched", "changed", "satisfied", "no_effect"),
        "Action delivery uncertain. Check the page before retrying.",
        code="action_uncertain",
    )
    if status == "no_effect":
        session.pending_speech = pending
    return receipt


def run(session, speech, capture, *, closing=False, recovery=None):
    scope = capture.get("scope")
    if not scope:
        return "Page changed or unavailable. Say Recover draft."
    if not allowed(session, speech, capture):
        return "Private or sensitive request. Kept local."
    keys = session.keyboard is not None
    view = haiku.snapshot((yield {"op": "observe"}))
    conversation = haiku.Conversation(
        speech,
        view,
        keys,
        session.debug.wrap(session.transport, session.request),
        history=session.history.recent(exclude=session.turn),
        recovery=recovery,
        screenshots=session.store.screenshots,
    )
    result = selected = None
    retried = False
    dispatched = set()
    if recovery:
        dispatched.update(map(control, recovery["steps"][: recovery["completed"]]))
    _, _, heard = recognize(speech, session.store.corrections)
    refused = {"status": "Screenshot unavailable. Use observe."}
    calls = 0
    while True:
        if calls >= session.tool_limit:
            answer = yield {
                "op": "reply",
                "question": "Tool limit reached. Continue? Say Yes or Cancel.",
            }
            if answer not in YES:
                return "Cancelled"
            calls = 0
        rows = {row["id"]: row for row in view["rows"] if "id" in row}
        check(
            (yield {"op": "cloudCheck"}).get("ok")
            and not session.store.disabled(scope),
            "Page unavailable or private.",
        )
        conversation.screenshots = session.store.screenshots
        if result and "image" in result and not conversation.screenshots:
            result = refused
        name, data = yield {
            "op": "network",
            "conversation": conversation,
            "result": result,
        }
        calls += 1
        turn = session.turn
        record = session.history.record
        if name == "screenshot":
            result = refused
            if session.store.screenshots and not session.store.disabled(scope):
                result = (
                    yield {"op": "screenshot", "scope": scope, "view": view["view"]}
                ) or refused
            record(
                turn, name, status="captured" if "image" in result else "unavailable"
            )
            continue
        # Keep a direct repeat request from turning the reply into an auto-sent draft.
        if name == "finish" and re.match(
            r"^(?:please )?(?:repeat\b|say .+ again\b|confirm\b|"
            r"(?:which|what|where|when|who|how|would|could|can|do|did|are|is|should|shall)\b.*\?)",
            data.get("message", "").strip(),
            re.IGNORECASE,
        ):
            name, data = "ask", {"question": data["message"]}
        if name == "finish":
            if data.get("dictate"):
                check(
                    recovery is None and session.pending_speech is not None,
                    "Cannot dictate after an action.",
                )
                record(turn, name, status="dictate")
                return None
            if "error" in data:
                record(turn, name, data["error"], status="failed")
                return data["error"]
            message = data.get("message", "")
            if message:
                check(
                    (yield {"op": "notice", "text": message, "final": True}).get("ok"),
                    "Answer unavailable on this page.",
                )
            record(turn, name, message, status="answered" if message else "finished")
            session.pending_speech = None
            return "Answer shown" if message else ""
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
            record(turn, name, status="observed")
            result = view
            continue
        if name == "ask":
            result, choice = yield from ask(session, data, rows, heard)
            if choice:
                selected = choice
            continue
        if name != "act":
            if selected:
                check(
                    name in ("get_command", "list_commands"),
                    "Choice changed. Try again.",
                )
            try:
                result = yield from command(session, scope, name, data, dispatched)
            except ValueError as exc:
                result = {"error": str(exc)}
            replay = name == "run_command" and "steps" in result
            if replay:
                steps = result["steps"]
                session.pending_speech = None
                outcome = yield from session.play(steps)
                dispatched.update(map(control, steps[: outcome["completed"]]))
                result.update(outcome)
            record(
                turn,
                name,
                data.get("name", ""),
                status=result.get(
                    "status", "failed" if "error" in result else "returned"
                ),
                effect=result.get("error", data.get("new_name", "")),
            )
            if replay:
                view = haiku.snapshot((yield {"op": "observe"}))
                result.update(view)
            continue
        try:
            target = validate(data, rows, keys)
        except haiku.Failure as exc:
            record(turn, data["operation"], status="rejected", effect=exc.code)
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
        if selected:
            check(target == selected, "Choice changed. Try again.")
            selected = None
        op, args = data["operation"], data["args"]
        row = rows.get(target)
        click = op in ("click", "set_state")
        if click and control(row) in dispatched:
            record(turn, op, target=row, status="duplicate")
            return ""
        detail = args.get("text") or args.get("key") or args.get("command_id", "")
        if op == "set_state":
            detail = str(args["state"])
        try:
            result = yield from act(session, data, closing)
        except haiku.Failure:
            record(turn, op, detail, target=row, status="failed")
            raise
        status = result["status"]
        record(
            turn,
            op,
            detail,
            target=result.get("step") or row,
            status=status,
            effect=str(result.get("effect", "")),
        )
        if op == "run":
            return result["note"] or "Navigation outcome unknown. Check the page."
        if click and status != "no_effect":
            dispatched.add(control(row))
        view = haiku.snapshot((yield {"op": "observe"}))
        result = {**result, **view}
