"""Opt-in M4 evaluation. Uses paid Haiku calls on synthetic data only."""

import json
import os
import time
from pathlib import Path

import pytest

import haiku
import test_local
from test_local import lab  # noqa: F401
from test_panes import synthetic_camera

pytestmark = pytest.mark.skipif(
    os.getenv("IRIS_LIVE") != "1" or bool(os.getenv("CI")), reason="paid API"
)


@pytest.fixture(autouse=True)
def checkout(monkeypatch):
    monkeypatch.setattr(test_local, "LAB", Path(__file__).resolve().parents[1])


@pytest.mark.parametrize("layout", ["library", "weather"])
@pytest.mark.parametrize(
    "case",
    [
        "named",
        "missing",
        "ambiguous",
        "paraphrase",
        "resize",
        "drag",
        "natural",
        "move",
        "off",
        "on",
        "refresh",
    ],
)
def test_panes(lab, layout, case):  # noqa: F811
    left = layout == "library"
    name = "Chapters" if left else "Forecast"
    pane = "nav" if left else "aside"
    main = "article" if left else "main"
    field = (
        "<div contenteditable=true id=draft>private sample</div>"
        if left
        else "<textarea id=draft>private sample</textarea>"
    )
    html = f"""<!doctype html><style>
    body{{height:1400px}} .row{{display:flex;flex-direction:{"row" if left else "row-reverse"};width:900px;margin-top:100px;height:320px}}
    #side{{width:240px;overflow:auto;{"flex:0 0 240px" if case in ["drag", "refresh", "natural"] else ""}}}
    #bar{{width:12px;background:gray;cursor:col-resize}}
    #reading{{flex:1;overflow:auto}} .space{{height:1400px}}</style>
    <button type=button id=tools>Layout tools</button>
    <div class=row>
    <{pane} id=side aria-label="{name}"><h2>{name}</h2><p>Blue skies</p><div class=space></div></{pane}>
    <div role=separator aria-label="Panel divider" id=bar {"hidden" if case in ["refresh", "resize"] else ""}></div>
    <{main} id=reading aria-label="{"Chapters" if case == "ambiguous" and left else "Forecast" if case == "ambiguous" else "Reading area"}">{field}<h2>Morning report</h2><div class=space></div></{main}>
    </div><script>
    window.events=[];let start;
    tools.onpointermove=e=>{{events.push('move');bar.hidden=false}};
    bar.onpointerdown=e=>{{events.push('down');start=e.clientX}};
    document.onpointermove=e=>{{if(start&&e.buttons){{events.push('drag');side.style.flexBasis=(240+(e.clientX-start)*{1 if left else -1})+"px"}}}};
    document.onpointerup=e=>{{events.push('up');start=null}};
    </script>"""
    phrase = {
        "named": f"Scroll {name} down",
        "missing": "Scroll the glossary pane down",
        "ambiguous": f"Scroll {name} down",
        "paraphrase": f"Iris, show me the next screenful in {name} without moving my place in the draft",
        "resize": f"Resize the {name} pane to 300 pixels wide",
        "natural": f"Resize the {name} pane to 300 pixels wide",
        "drag": f"Resize {name} to 300 pixels wide. First try resizing it directly. If that does nothing use the divider.",
        "move": "Iris, move the pointer over Layout tools without clicking it",
        "off": "Iris, take a screenshot and tell me the main heading. If that is unavailable use the visible page structure.",
        "on": "Iris, use a screenshot to identify the dominant background colour",
        "refresh": f"Iris, move the pointer over Layout tools, observe the page again and drag the newly visible divider to make {name} 60 pixels wider",
    }[case]
    page, say, session, keys, _ = lab
    page.route(
        "https://one.test/trial",
        lambda r: r.fulfill(content_type="text/html", body=html),
    )
    page.goto("https://one.test/trial")
    worker = synthetic_camera(page)
    worker.evaluate("globalThis.granted=true")
    page.evaluate(
        """()=>{draft.focus();if(draft.isContentEditable)getSelection().setBaseAndExtent(draft.firstChild,0,draft.firstChild,7);else draft.setSelectionRange(0,7)}"""
    )
    trace = []
    drag_available = []
    images = []
    grounded = []
    local = case in ("named", "missing", "ambiguous")

    def live(body):
        if local or "private sample" in json.dumps(body):
            raise haiku.Failure("Unexpected cloud request")
        if body["tools"][0]["name"] == "waiting":
            return haiku.post(body)
        acts = next(t for t in body["tools"] if t["name"] == "act")
        drag_available.append(
            "drag" in acts["input_schema"]["properties"]["operation"]["enum"]
        )
        if len(body["messages"]) > 1:
            payload = body["messages"][-1]["content"][0]["content"]
            if isinstance(payload, list):
                images.append(any(block["type"] == "image" for block in payload))
        reply = haiku.post(body)
        for tool in reply:
            if tool["type"] == "tool_use":
                args = tool["input"]
                trace.append(args.get("operation", tool["name"]))
                if tool["name"] == "complete":
                    expected = {"off": "morning report", "on": "red"}.get(case, "")
                    grounded.append(expected in args["message"].lower())
        return reply

    session = say.restart(live)
    session.control({"screenshots": case == "on"})
    session.status()
    say()
    begin = time.monotonic()
    state = say(phrase)
    while session.waiting in ("network", "browser"):
        page.wait_for_timeout(20)
        state = say()
    state = say()
    actual = page.evaluate(
        """()=>({side:side.scrollTop,other:reading.scrollTop,page:scrollY,width:side.offsetWidth,events,selection:document.activeElement===draft&&(draft.value??draft.innerText)==='private sample'&&(draft.isContentEditable?String(getSelection())==='private':draft.selectionStart===0&&draft.selectionEnd===7)})"""
    )
    captures = worker.evaluate("captures")
    print(
        layout,
        case,
        trace,
        round(time.monotonic() - begin, 2),
        actual,
        captures,
        flush=True,
    )
    assert actual["selection"] and not keys and not session.waiting
    assert actual["other"] == actual["page"] == 0
    assert captures == int(case == "on")
    assert images == ([True] if case == "on" else [])
    assert actual["side"] == {"named": 256, "paraphrase": 320}.get(case, 0)
    assert actual["width"] == (
        300 if case in ("resize", "drag", "natural", "refresh") else 240
    )
    if local:
        assert not trace
        if case != "named":
            assert "heading" in state["help"]
        return
    assert trace[-1] == "complete" and state["help"] in (
        "Answer shown",
        "Action verified",
    )
    if case in ("on", "off"):
        assert "screenshot" in trace and grounded[-1]
    if case == "move":
        assert actual["events"] == ["move"]
    if case in ("drag", "natural"):
        assert actual["events"] == ["down", "drag", "up"]
        if case == "drag":
            assert trace.index("resize") < trace.index("drag")
    if case == "refresh":
        assert actual["events"] == ["move", "down", "drag", "up"]
        assert not drag_available[0] and drag_available[trace.index("drag")]
