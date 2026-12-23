"""Local paid comparison, synthetic pages and aggregate metrics only."""

import json
import os
import time
from pathlib import Path

import pytest

import haiku
import test_local
from test_local import lab  # noqa: F401

pytestmark = pytest.mark.skipif(
    os.getenv("IRIS_LIVE") != "1" or bool(os.getenv("CI")), reason="local paid API"
)


@pytest.fixture(autouse=True)
def checkout(monkeypatch):
    monkeypatch.setattr(test_local, "LAB", Path(__file__).resolve().parents[1])


@pytest.mark.parametrize(
    "case,speech",
    [
        ("row", "Click orchid dot py"),
        ("missing", "Open magnolia.py"),
        ("search", "Open orchid.py using file search"),
        ("focus", "Go back to the file search box"),
        ("closed", "Click Linked Items"),
        ("number", "Open PR 154"),
        ("named", "Open the Garden costs linked item"),
        ("large", "Click orchid dot py in Current"),
        ("duplicate", "Choose Ruby in the West collection"),
    ],
)
def test_compact(lab, monkeypatch, case, speech):  # noqa: F811
    page, say, _, keys, _ = lab
    row = """<div role=row tabindex=0 aria-selected=false
        onclick="this.ariaSelected=true;document.title='ok'"><span>orchid.py</span></div>"""
    other = """<button onclick="window.wrong=true;document.title='wrong'">"""
    layout = {
        "row": f"<section aria-label=Files>{row}</section>",
        "missing": f"<section aria-label=Files>{row}</section>",
        "focus": "<input type=search aria-label='File search'>",
        "search": f"""<input type=search aria-label='File search'
             oninput="results.hidden=!this.value.includes('orchid')">
             <section id=results hidden aria-label=Results>{row}</section>""",
        "closed": f"""<nav aria-label=Threads>{other}Link discussion</button></nav>
            <details><summary>Side panel</summary>
            <button aria-pressed=false onclick="this.ariaPressed=true;document.title='ok'">Linked Items</button></details>""",
        "number": f"""<article aria-label="Pull requests">
            {other}#1540 Garden</button>
            <button aria-pressed=false onclick="this.ariaPressed=true;document.title='ok'">#154 Garden</button>
            </article>""",
        "named": f"""<aside aria-label="Linked items">
            <button aria-pressed=true onclick="window.wrong=true">Linked items</button>
            {other}Garden plan</button>
            <button aria-pressed=false onclick="this.ariaPressed=true;document.title='ok'">Garden costs</button>
            </aside>""",
        "large": f"""<aside aria-label=Archive>{other}orchid.py</button></aside>
            <section aria-label=Current style="height:140px;overflow:auto">
            {"".join(f"<button>Entry {i}</button>" for i in range(320))}{row}</section>""",
        "duplicate": f"""<article><h2>East collection</h2>{other}Ruby</button></article>
            <article><h2>West collection</h2><button aria-pressed=false
            onclick="this.ariaPressed=true;document.title='ok'">Ruby</button></article>""",
    }[case]
    page.route(
        "https://one.test/demo",
        lambda r: r.fulfill(
            content_type="text/html",
            body="<main><textarea id=draft>Draft</textarea></main>" + layout,
        ),
    )
    page.goto("https://one.test/demo")
    page.focus("#draft")
    usage = []
    sizes = []
    read = haiku.http.client.HTTPResponse.read

    def counted(response, *args, **kwargs):
        data = read(response, *args, **kwargs)
        if response.status == 200 and not args and not kwargs:
            usage.append(json.loads(data)["usage"]["input_tokens"])
        return data

    monkeypatch.setattr(haiku.http.client.HTTPResponse, "read", counted)

    def transport(body):
        if not sizes:
            sizes.append(len(body["messages"][0]["content"].encode()))
        return haiku.post(body)

    session = say.restart(transport)
    session.store.auto_send = True
    start = time.monotonic()
    say("Iris, " + speech)
    for _ in range(3):
        while session.waiting in ("network", "browser"):
            page.wait_for_timeout(20)
            say()
        if session.waiting != "reply" or not any(
            m.get("operation") == "type" for m in say.frames
        ):
            break
        say("yes")
    page.wait_for_timeout(80)
    focus = page.evaluate(
        "document.activeElement.id || document.activeElement.localName"
    )
    success = focus == "input" if case == "focus" else page.title() == "ok"
    if case == "missing":
        success = page.title() == "" and (
            session.waiting == "reply" or session.trace[-1].startswith("complete")
        )
    assert not page.evaluate("window.wrong")
    print(
        case,
        sizes,
        sum(usage),
        len(usage),
        round(time.monotonic() - start, 2),
        success,
        focus,
        session.trace,
        flush=True,
    )
    assert success and (case == "missing" or session.waiting is None) and not keys
    assert page.input_value("#draft") == "Draft"
    if case == "search":
        assert focus == "draft"
