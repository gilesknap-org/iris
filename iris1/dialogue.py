"""Validate one Haiku tool at a time. All browser work goes via Session."""

import math
import re

import haiku
from routing import accepted_wake, key_name, normalize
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


def spoken_hundreds(name):
    """Keep a spoken identifier together so 'one' cannot favor a sibling title."""
    units = NUMBERS[:9]
    small = list(NUMBERS) + [
        "eleven",
        "twelve",
        "thirteen",
        "fourteen",
        "fifteen",
        "sixteen",
        "seventeen",
        "eighteen",
        "nineteen",
    ]
    tens = [
        "twenty",
        "thirty",
        "forty",
        "fifty",
        "sixty",
        "seventy",
        "eighty",
        "ninety",
    ]
    words = name.split()
    if {"thousand", "million", "billion", "trillion"}.intersection(words):
        return name
    for i, word in enumerate(words):
        if word != "hundred" or not i or words[i - 1] not in units:
            continue
        value = 100 * (units.index(words[i - 1]) + 1)
        end = i + 1
        j = end + (words[end : end + 1] == ["and"])
        if j < len(words) and words[j] in small:
            value += small.index(words[j]) + 1
            end = j + 1
        elif j < len(words) and words[j] in tens:
            value += 10 * (tens.index(words[j]) + 2)
            end = j + 1
            if end < len(words) and words[end] in units:
                value += units.index(words[end]) + 1
                end += 1
        return " ".join([*words[: i - 1], str(value), *words[end:]])
    return name


def selection_problem(speech, rows, target, action):
    """Reject conflicting item identities while allowing discovery controls."""
    wake = accepted_wake(normalize(speech))
    request = wake[2] if wake else normalize(speech)
    command = re.fullmatch(
        r"(?:please )?(click|open|select|choose) (?:on )?(?:the )?(.+)", request or ""
    )
    if not command:
        return
    verb, name = command.groups()
    row = rows[target]
    if verb == "open" and row.get("expanded"):
        title = normalize(row["label"])
        if f" {request} " in f"{title} ":
            return (
                "An already expanded disclosure quotes the request. Ignore that history. "
                "Use set_state true on the off general-purpose side panel or sidebar, never a specialized tool. Inspect its add/view menu."
            )
    if verb == "open" and row.get("pressed") and not action["args"].get("state"):
        return "This control is already pressed. Check which view it identifies. If the requested view is absent, inspect the menu for adding views."
    label = " ".join(row.get(k, "") for k in ("label", "text", "tooltip")).casefold()
    # Keep punctuation for filenames. A shared extension isn't a match.
    files = r"(?<![\w.-])[\w-]+(?:\.[\w-]+)+(?![\w.-])"
    # Keep separately spoken letters together before extracting an identifier.
    spoken = re.sub(
        r"(?<= dot )[a-z](?: [a-z])+\b", lambda m: m[0].replace(" ", ""), speech.casefold()
    )
    wanted = re.findall(files, spoken.replace(" dot ", ".").rstrip("."))
    offered = re.findall(files, label)
    if wanted and offered:
        if set(wanted).isdisjoint(offered):
            return "Different filename. Look for an exact match or report it missing."
        return
    # A count on a disclosure is not the identity of an item inside.
    if row.get("popup") or row.get("expanded") is False:
        return
    words = set(normalize(label).split())
    if "hundred" in name:
        name = spoken_hundreds(name)
    numbers = set(re.findall(r"\b\d+\b", name))
    identifiers = re.findall(r"#\s*(\d+)\b", row["label"] + " " + row.get("text", ""))
    offered_numbers = identifiers or [w for w in words if w.isdigit()]
    if numbers and offered_numbers and numbers.isdisjoint(offered_numbers):
        return "Different number. Look for the requested number or report it missing."
    if row["role"] == "menuitem":
        return
    terms = set(name.split())
    shared = terms & words
    # A bare topic inside a link title may name an available view instead.
    if (
        verb == "open"
        and row["role"] in ("a", "link")
        and name.isalpha()
        and f" {name} " in normalize(row["label"])
        and any(
            r.get("pressed") or (r["role"] == "tab" and r.get("state"))
            for r in rows.values()
        )
        and any(
            r.get("popup") == "menu"
            and r.get("expanded") is False
            and re.search(r"\b(?:view|panel|pane|tab)s?\b", r["label"], re.IGNORECASE)
            for r in rows.values()
        )
    ):
        return (
            "The link only mentions the requested name inside a longer title. "
            "Inspect the view menu now and select the matching collection."
        )
    # A topic embedded in several longer titles cannot identify one of them.
    if (
        verb == "open"
        and row["role"] == "button"
        and "pressed" not in row
        and f" {name} " in normalize(row["label"])
        and any(
            peer is not row
            and peer["role"] == "button"
            and f" {name} " in normalize(peer["label"])
            for peer in rows.values()
        )
        and (panels := haiku.closed_panels(rows.values()))
    ):
        return (
            "Several titles merely mention the destination. Explore the general panel "
            "or sidebar with set_state true and inspect its view menu. Closed controls: "
            + ", ".join(panels)
        )
    if shared and any(
        peer["role"] == row["role"]
        and peer.get("parent") == row.get("parent")
        and "click" in peer["operations"]
        and shared < terms.intersection(normalize(peer["label"]).split())
        for peer in rows.values()
    ):
        return "Another entry matches more of the requested name. Check the labels."
    if (
        verb == "click"
        and not terms <= words
        and not (words and words <= terms)
        and not terms.intersection(NUMBERS + ORDINALS)
        and not numbers
        and "pressed" not in row
        and any(r.get("expanded") is False for r in rows.values())
    ):
        return "Unrelated label. Expand a relevant collapsed section and inspect it."


def numbered_buttons(speech, rows, item):
    """A shared label alone cannot choose between numbered buttons on different rows."""

    def topic_of(row):
        match = re.fullmatch(r"\d+\s+(.+)", row["label"])
        return normalize(match[1]) if match else None

    topic = topic_of(item)
    if not topic:
        return []
    words = normalize(speech)
    wake = accepted_wake(words)
    request = wake[2] if wake else words
    if not re.fullmatch(
        r"(?:(?:can|could|would) you )?(?:please )?"
        r"(?:(?:show(?: me)?|open|view|bring up|click(?: on)?|select|choose) (?:the )?)?"
        + re.escape(topic)
        + r"(?: please)?",
        request or "",
    ):
        return []
    return [
        key
        for key, row in rows.items()
        if row["role"] == "button"
        and "click" in row["operations"]
        and topic_of(row) == topic
    ]


def tied_items(speech, rows, target):
    """A shared partial name cannot distinguish selectable entries."""
    item = rows.get(target)
    if item and item["role"] == "button":
        return numbered_buttons(speech, rows, item)
    if not item or item["role"] not in ("treeitem", "option", "a", "link"):
        return []
    words = set(normalize(speech).split())
    if words.intersection(NUMBERS + ORDINALS) or any(w.isdigit() for w in words):
        return []
    shared = words.intersection(normalize(item["label"]).split())
    link = item["role"] in ("a", "link")
    if not shared or (link and (not item.get("parent") or len(shared) < 2)):
        return []
    return [
        key
        for key, row in rows.items()
        if row["role"] == item["role"]
        and (not link or row.get("parent") == item["parent"])
        and "click" in row["operations"]
        and row.get("region") == item.get("region")
        and words.intersection(normalize(row["label"]).split()) == shared
    ]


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
    changed = clarified = retried = False
    dispatched = set()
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
        proposal = None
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
        if (
            name == "act"
            and not selected
            and data["operation"] in ("click", "set_state")
            and (problem := selection_problem(speech, rows, target, data))
        ):
            session.trace[-1] += " rejected:selection"
            result = {"status": "Not clicked. " + problem}
            continue
        if (
            name == "act"
            and not clarified
            and data["operation"] in ("click", "set_state")
        ):
            ties = tied_items(speech, rows, target)
            if len(ties) > 1:
                proposal = data
                name, data = (
                    "ask",
                    {
                        "question": "Which item?",
                        "choices": ties if len(ties) <= 10 else [],
                    },
                )
        if name == "ask":
            clarified = True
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
                shown = yield {"op": "notice", "text": question, "ids": ids}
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
                if not ids or normalize(reply) != "free":
                    break
                question = "I heard “free”. Say “number” followed by your choice."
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
            if not proposal or not selected:
                if proposal:
                    result["status"] = (
                        "Not executed. User clarified the ambiguous name."
                    )
                continue
            data = {**proposal, "args": {**proposal["args"], "target": selected}}
            target = validate(data, rows, keys)
        if selected:
            check(target == selected, "Choice changed. Try again.")
            selected = None
        op, args = data["operation"], data["args"]
        if op in ("click", "set_state"):
            # IDs change on every observation, including a redraw of the same button.
            row = rows[target]
            control = (row["role"], normalize(row["label"]))
            if control in dispatched:
                return "Click issued. Check the result."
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
                "temporary": data.get("temporary", False),
            }
        if op in ("click", "set_state") and data.get("final_click"):
            action["finalClick"] = True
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
        sent = receipt.get("status") == "dispatched" and op in ("click", "set_state")
        if sent:
            check(
                not confirmed
                and not re.match(
                    r"^(send|submit|delete|duplicate)\b", normalize(row["label"])
                ),
                "Click sent. Check the result before repeating it.",
                code="action_uncertain",
            )
            if data.get("final_click") and row.get("pressed") is not False:
                return "Click issued. Check the result."
            dispatched.add(control)
            receipt["effect"] = (
                "Click sent once. Effect unknown. Never repeat it. Inspect these fresh "
                "rows and continue the task. If still loading, observe again. "
                "Without evidence report only that the click was sent."
            )
        check(
            sent or receipt.get("status") in ("changed", "satisfied", "no_effect"),
            "Click delivery uncertain. Check the page before retrying."
            if op in ("click", "set_state")
            else "Action outcome uncertain. Check the page before retrying.",
            code="action_uncertain",
        )
        changed = receipt["status"] == "changed"
        if receipt["status"] == "no_effect":
            session.pending_speech = pending
        result = receipt
        if proposal:
            result = {
                **receipt,
                "user_selected_target": target,
                "selection": "The user resolved the ambiguity before dispatch.",
            }
            if (sent or changed) and proposal["args"]["target"] != target:
                result["selection"] = {
                    "proposed_target_not_executed": proposal["args"]["target"],
                    "user_chose_and_browser_acted_on": rows[target]["label"],
                    "reason": "The user resolved the ambiguity before dispatch. Only the chosen row received the action.",
                }
        if sent or proposal or data.get("return_dom") or op in ("type", "focus", "scroll"):
            view = haiku.snapshot((yield {"op": "observe"}))
            result = {**result, **view}
            if sent and row.get("pressed") is False:
                previous = {r["label"] for r in rows.values() if r.get("popup")}
                menus = [
                    r["id"] for r in view["rows"]
                    if r.get("popup") and r["label"] not in previous
                ]
                if menus:
                    result["new_popup_controls"] = menus
                    result["next_step"] = (
                        "Check the active view. If the requested collection is absent, "
                        "inspect the newly revealed view menu now. Ignore inactive item tabs."
                    )
    return "Stopped after 12 tool calls. Check the page."
