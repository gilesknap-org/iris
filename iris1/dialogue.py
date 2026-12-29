"""Validate one Haiku tool at a time. All browser work goes via Session."""

import math
import re

import haiku
from routing import Result, Scroll, key_name, normalize, recognize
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


class NotApproved(Exception):
    """The speaker replied to a local preview without authorising it."""


class Rejected(haiku.Failure):
    """A tool proposal that can be corrected without bypassing consent."""


def check(
    ok,
    message="Not executed. Check the tool arguments.",
    *,
    code="validation",
):
    if not ok:
        raise Rejected(message, code)


def validate(action, rows, keys):
    op, args = action["operation"], action["args"]

    def number(value):
        return type(value) in (int, float) and math.isfinite(value)

    check(op in haiku.OPERATIONS, code="unknown_operation")
    check(
        set(args) == set(haiku.OPERATIONS[op].split(",")),
        code="operation_fields",
    )
    if op == "run":
        check(
            isinstance(args["command_id"], str)
            and args["command_id"] in haiku.COMMANDS,
            code="command_id",
        )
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
            target = args.get("target", args.get("region"))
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


def ask(session, data, rows, heard):
    selected = None
    choices = data.get("choices", [])
    # Choices in words are read out. Only controls get numbers on the page.
    ids = choices if all(i in rows and rows[i]["operations"] for i in choices) else []
    if ids:
        check(
            2 <= len(ids) <= 10 and len(set(ids)) == len(ids),
            code="choice_count",
        )
    question = (
        "Which do you want? Say “number” followed by your choice."
        if ids
        else " ".join([data["question"], *(f"“{i}”" for i in choices)])
    )
    if re.search(r"\bv\d+e\d+\b", question):
        question = "Which item do you mean? Say its name."
    shown = yield {
        "op": "notice",
        "text": f"Heard “{heard}”.\n{question}",
        "ids": ids,
    }
    check(shown.get("ok"), "Question targets changed. Try again.")
    ids = shown["ids"]
    session.history.record(session.turn, "ask", question, status="shown")
    reply = yield {
        "op": "reply",
        "question": "Say Stop to dismiss.",
        "natural": True,
    }
    _, _, choice = recognize(reply, session.store.corrections)
    index = number(choice) if ids else None
    if index is not None:
        check(index < len(ids), "No such choice.", code="choice_changed")
        selected = ids[index]
        check(
            (yield {"op": "validate", "id": selected}).get("ok"),
            "Choice disappeared or changed.",
            code="choice_changed",
        )
        session.history.record(
            session.turn, "choice", target=rows[selected], status="selected"
        )
        result = {"choice": selected, "spoken_reply_from_user": reply}
    else:
        if not haiku.safe(reply):
            raise haiku.Failure("Sensitive reply withheld locally.")
        result = {"spoken_reply_from_user": reply}
    yield {"op": "dismiss"}
    return result, selected


def control(step):
    # Observation IDs change even when the same button is redrawn.
    return step["role"], normalize(step["label"])


UNCERTAIN = "Action may have happened. Inspect before trying again."
REPORT_ONLY = "Inspect and report only. No more actions this turn."


def track_replay(dispatched, steps, outcome):
    completed = outcome["completed"]
    dispatched.update(map(control, steps[:completed]))
    if outcome["status"] == "uncertain":
        step = steps[completed]
        if step["role"] == "searchbox":
            return True
        dispatched.add(control(step))
    return False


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
        if not haiku.safe(existing):
            raise haiku.Failure("Sensitive command withheld locally.")
        return {"command": existing}
    if tool == "run_command":
        bound = library.bind(scope, **data)
        if not bound:
            return {"error": "Check command arguments."}
        steps = bound["steps"]
        if not haiku.safe(steps):
            raise haiku.Failure("Sensitive command withheld locally.")
        check(
            not any(control(step) in dispatched for step in steps),
            "Command would repeat an earlier action.",
        )
        return {"steps": steps}

    if existing and tool == "remember":
        question = f"Replace “{name}”?"
        # Only the bound document receives the name, in its closed notice.
        shown = yield {"op": "notice", "text": question + " Say Yes or Cancel."}
        check(shown.get("ok"), "Command confirmation unavailable.")
        reply = yield {
            "op": "reply",
            "question": "Review the command. Say Yes or Cancel.",
        }
        yield {"op": "dismiss"}
        if reply != "yes":
            raise haiku.Failure("Cancelled")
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
    if status == "saved":
        return {
            "status": status,
            "name": name,
            "user_notified": False,
            "reply_options": ["Okay", "Rename", "Delete"],
        }
    if status == "forgotten":
        shown = yield {"op": "notice", "text": f"Forgot “{name}”.", "final": True}
        return {"status": status, "name": name, "user_notified": bool(shown.get("ok"))}
    return {"status": status}


def act(session, data, closing, *, explicit_click=False):
    op, args = data["operation"], data["args"]
    if op == "run":
        if data.get("confirm"):
            answer = yield {
                "op": "reply",
                "question": haiku.COMMANDS[args["command_id"]] + "? Say Yes or Cancel.",
            }
            if answer != "yes":
                raise haiku.Failure("Cancelled")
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
            "explicitClick": explicit_click,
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
        if answer != "yes":
            raise haiku.Failure("Cancelled")
        session.pending_speech = None
        receipt = yield {**action, "confirmed": True}
    if op == "press":
        if not receipt.get("expires"):
            raise haiku.Failure("Key not pressed. Target unavailable.")
        try:
            status = session.keyboard.press(
                {"key": key, "expires": receipt["expires"], "confirmed": confirmed}
            )
        except OSError:
            status = "unknown"
        if status != "pressed":
            raise haiku.Failure("Key delivery unverified.")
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


def choose_editor(session, speech, capture, view=None):
    # Keep one local copy until insertion is verified, including on Cancel.
    draft = len(session.drafts)
    session.drafts.append(speech)
    session.pending_speech = None
    held = "Draft held."
    if not allowed(session, speech, capture):
        return held
    if view is None:
        view = haiku.snapshot((yield {"op": "observe"}))
    boxes = {r["id"]: r for r in view["rows"] if "type" in r.get("operations", [])}
    if not boxes:
        return held
    picker = haiku.Conversation(
        "No text box is focused. Ask which box should receive the held dictation. "
        "Include the available names in the question. Allow for speech recognition errors. Use the speaker's reply to "
        "choose the box, asking again if unclear.",
        {**view, "rows": list(boxes.values())},
        False,
        session.debug.wrap(session.transport, session.request),
    )
    picker.choosing_editor = True
    selected = None
    result = None
    for _ in range(session.tool_limit):
        if not (yield {"op": "cloudCheck"}).get("ok") or session.store.disabled(
            capture["scope"]
        ):
            return held
        name, data = yield {
            "op": "network",
            "conversation": picker,
            "activity": "choosing a text box",
            "result": result,
        }
        if name == "ask":
            result, selected = yield from ask(session, data, boxes, speech)
            if normalize(result["spoken_reply_from_user"]) in ("cancel", "cancel all"):
                return held
            continue
        target = data.get("text_box_id")
        if (
            name != "dictate"
            or target not in boxes
            or (selected and selected != target)
        ):
            return held
        action = {"operation": "type", "args": {"target": target, "text": speech}}
        receipt = yield from act(session, action, False)
        if receipt["status"] == "changed":
            session.drafts.pop(draft)
            session.history.record(session.turn, "insert", status="inserted")
            return "Inserted"
        return held
    return held


def run(
    session,
    speech,
    capture,
    *,
    closing=False,
    scroll_mode=None,
    shortcuts=False,
    learning=False,
    recovery=None,
    failure=None,
    attempted=None,
    uncertain=False,
    read_only=False,
):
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
    if learning:
        conversation.context["intent"] = (
            "The speaker asked to save their recent actions as a reusable command. "
            "History includes local actions, even if the controls are no longer visible."
        )
    if not (failure or read_only or recovery or attempted or uncertain):
        conversation.decision = session.decision
        conversation.decision_log = session.debug.decision_logger(session.request)
        if shortcuts and session.decision:
            conversation.iris = {
                "keyboard": keys,
                "last_dictation_can_be_cancelled": capture.get("canCancel"),
                "scroll_mode": scroll_mode,
                "panes": [
                    r
                    for r in capture.get("regions", [])
                    if haiku.safe(r) and haiku.history_safe(r)
                ],
            }
    result = selected = None
    if session.pending_speech and not failure:
        conversation.dictate = "focused" if capture.get("editing") else "draft"
        purpose = (
            "control Iris, the page or the browser"
            if conversation.iris
            else "operate this page or browser"
        )
        conversation.context["focus"] = (
            "An editor is focused. Consider whether the speaker is continuing their "
            "conversation with someone through that editor, even when discussing "
            "the application itself. "
            f"Unless the speaker is asking to {purpose}, "
            "the words are for the editor, even if phrased as instructions. Use dictate."
            if capture.get("editing")
            else f"No editor is focused. When asked to {purpose}, act. Use dictate to hold other speech in a local draft."
        )
    if failure:
        conversation.context["local_outcome"] = failure
    dispatched = set()
    last_click = None
    if attempted:
        dispatched.add(control(attempted))
    if recovery:
        read_only = track_replay(dispatched, recovery["steps"], recovery)
        uncertain = recovery["status"] == "uncertain"
    elif uncertain and not attempted:
        read_only = True
    if uncertain:
        conversation.context["uncertain"] = UNCERTAIN
    if read_only:
        conversation.context["read_only"] = REPORT_ONLY
    _, wake, heard = recognize(speech, session.store.corrections)
    conversation.addressed = bool(wake)
    refused = {"status": "Screenshot unavailable. Use observe."}
    calls = 0
    activity = "interpreting your request"
    click_dispatched = False
    performed = False
    scroll_limit = None
    while True:
        if calls >= session.tool_limit:
            answer = yield {
                "op": "reply",
                "limit": True,
                "question": "Tool limit reached. Continue? Say Yes or Cancel.",
            }
            if answer != "yes":
                return "Cancelled"
            calls = 0
        rows = {row["id"]: row for row in view["rows"] if "id" in row}
        cloud = yield {"op": "cloudCheck"}
        if not cloud and click_dispatched:
            session.history.record(
                session.turn, "observe", status="observation_unavailable"
            )
            return ""
        check(
            cloud.get("ok") and not session.store.disabled(scope),
            "Page unavailable or private.",
        )
        if not session.pending_speech or selected or read_only or recovery is not None:
            conversation.context.pop("focus", None)
        conversation.screenshots = session.store.screenshots
        if result and "image" in result and not conversation.screenshots:
            result = refused
        name, data = yield {
            "op": "network",
            "conversation": conversation,
            "activity": activity,
            "preview": speech
            if not calls
            and conversation.dictate == "focused"
            and "focus" in conversation.context
            else None,
            "result": result,
        }
        if name == "shortcut":
            # Only the first Jev decision can return a closed set of local
            # operations. A model cannot set approval or simulate a reply.
            session.pending_speech = None
            if "key" in data:
                return Result("key", speech, data["key"])
            if "scroll" in data:
                parts = data["scroll"]
                direction = parts["direction"]
                size = {"normal": 0.8, "small": 0.2, "large": 2.4}[parts["size"]]
                pane = parts.get("pane", "default")
                return Result(
                    "scroll",
                    speech,
                    pane,
                    Scroll(
                        None if pane == "current" else "",
                        "" if direction == "select" else direction,
                        size,
                    ),
                )
            return Result(data["command"], speech)
        if name == "handoff":
            # The conversation has already consumed this receipt. Recheck
            # the page before handing the history and latest view to Haiku.
            result = None
            continue
        calls += 1
        activity = "checking the page"
        click_dispatched = False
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
        if name == "invalid":
            result = data or None
            record(turn, name, status="rejected")
            continue
        try:
            if read_only:
                check(
                    name
                    in ("observe", "ask", "finish", "get_command", "list_commands"),
                    "Inspect and report only. No more actions this turn.",
                )
            # Keep a direct repeat request from turning the reply into an auto-sent draft.
            message = data.get("message", "").strip()
            if name == "finish" and (
                message.endswith("?")
                or re.match(
                    r"(?:please )?(?:repeat\b|say .+ again\b|confirm\b)",
                    message,
                    re.IGNORECASE,
                )
            ):
                name, data = "ask", {"question": data["message"]}
            if name == "dictate":
                check("focus" in conversation.context, "Dictation unavailable.")
                if conversation.dictate == "draft":
                    record(turn, name, status="held")
                    return (yield from choose_editor(session, speech, capture, view))
                record(turn, name, status="dictate")
                return None
            if name == "finish":
                message = data.get("error") or data.get("message", "")
                # A report-only turn cannot fix a local failure. Keep its
                # feedback if the model finishes without a message.
                if not message and read_only and failure:
                    record(turn, name, failure, status="failed")
                    return failure
                echo = (
                    not message
                    and not performed
                    and not (read_only or recovery or uncertain)
                )
                if echo:
                    outcome = scroll_limit or "No action confirmed."
                    message = f"Heard “{speech}”\n{outcome}"
                if message:
                    notice = {"op": "notice", "text": message, "final": True}
                    if echo or "error" in data:
                        notice["private"] = True
                    check(
                        (yield notice).get("ok"),
                        "Answer unavailable on this page.",
                    )
                record(
                    turn,
                    name,
                    message,
                    status="failed"
                    if "error" in data
                    else "answered"
                    if message
                    else "finished",
                )
                session.pending_speech = None
                return "Answer shown" if message else ""
            if name == "observe":
                if "inspect" in data and data["inspect"] not in rows:
                    data = {}
                view = haiku.snapshot((yield {"op": "observe", **data}))
                if selected:
                    selected = view.get("selected") or "missing"
                    check(
                        selected
                        and any(row.get("id") == selected for row in view["rows"]),
                        "Choice disappeared or changed.",
                    )
                record(turn, name, status="observed")
                result = view
                continue
            if name == "ask":
                try:
                    result, choice = yield from ask(session, data, rows, heard)
                except Rejected as exc:
                    # Invalid proposals never shown to the speaker do not
                    # imply a choice. Protect a real reply lost on redraw.
                    if exc.code == "choice_changed":
                        selected = "missing"
                    yield {"op": "dismiss"}
                    raise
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
                    read_only = track_replay(dispatched, steps, outcome)
                    result.update(outcome)
                    if outcome["status"] == "uncertain":
                        result["error"] = REPORT_ONLY if read_only else UNCERTAIN
                performed |= "status" in result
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
            # Keep the original tool call intact for history and replay.
            if data["operation"] == "scroll" and {"dx", "dy"} & data["args"].keys():
                data = {**data, "args": {"dx": 0, "dy": 0, **data["args"]}}
            target = validate(data, rows, keys)
            if selected:
                check(target == selected, "Choice changed. Try again.")
                selected = None
            op, args = data["operation"], data["args"]
            row = rows.get(target)
            click = op in ("click", "set_state")
            if (
                click
                and control(row) in dispatched
                and not (last_click and row.get("distinctFrom") == last_click)
            ):
                record(turn, op, target=row, status="duplicate")
                result = {
                    "status": "duplicate",
                    "error": "Already dispatched. Repeat blocked.",
                }
                continue
            detail = args.get("text") or args.get("key") or args.get("command_id", "")
            if op == "set_state":
                detail = str(args["state"])
            try:
                result = yield from act(
                    session, data, closing, explicit_click=heard.startswith("click ")
                )
            except haiku.Failure:
                record(turn, op, detail, target=row, status="failed")
                raise
            status = result["status"]
            performed |= status != "no_effect"
            scroll_limit = result.get("note") if op == "scroll" else None
            record(
                turn,
                op,
                detail,
                target=result.get("step") or row,
                status=status,
                effect=str(result.get("effect", "")),
            )
            if scroll_limit and result.get("repeatedLimit"):
                session.pending_speech = None
                return scroll_limit
            if op == "drag" and status == "no_effect":
                return "Divider didn't move."
            if op == "run":
                check(
                    status == "requested",
                    "Navigation uncertain.",
                    code="action_uncertain",
                )
                return result["note"]
            if row and row.get("label"):
                activity = "checking " + row["label"][:60]
            if click and status != "no_effect":
                # A satisfied state sent no input. A later action is still possible.
                if status != "satisfied":
                    dispatched.add(control(row))
                last_click = (
                    row.get("distinctFrom", target) if status == "dispatched" else None
                )
                # The fresh view replaces the previous DOM. Keep the actual
                # control beside its receipt, even if it has now disappeared.
                result["observed_target"] = {
                    key: row[key] for key in ("role", "label", "region") if key in row
                }
            observation = yield {"op": "observe"}
            click_dispatched = click and status == "dispatched"
            if click_dispatched and not observation:
                # A navigation can detach the bound document. Never repeat
                # the click or send context from a replacement page.
                record(turn, op, target=row, status="observation_unavailable")
                return ""
            view = haiku.snapshot(observation)
            result = {**result, **view}
        except NotApproved as exc:
            yield {"op": "dismiss"}
            result = {"status": "not approved", "spoken_reply_from_user": str(exc)}
            record(turn, name, status="declined")
        except Rejected as exc:
            record(turn, name, status="rejected", effect=exc.code)
            session.trace[-1] += " rejected:" + exc.code
            result = {"error": str(exc), "validation": exc.code}
            if exc.code == "action_uncertain":
                if op in ("click", "set_state"):
                    last_click = None
                    dispatched.add(control(row))
                read_only = op in ("press", "type")
                result["status"] = REPORT_ONLY if read_only else UNCERTAIN
            if exc.code in (
                "action_uncertain",
                "unknown_target",
                "unsupported_operation",
            ):
                view = haiku.snapshot((yield {"op": "observe"}))
                result.update(view)
                if selected:
                    selected = view.get("selected") or "missing"
