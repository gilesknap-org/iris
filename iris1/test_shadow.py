"""Nested components on intercepted pages, with fake keys and sends."""

from pathlib import Path

import pytest

import test_local
from test_dialogue import DONE, Script, action, initial
from test_local import lab  # noqa: F401


@pytest.fixture(autouse=True)
def checkout(monkeypatch):
    monkeypatch.setattr(test_local, "LAB", Path(__file__).resolve().parent)


def component(page, filename):
    layout = (
        "<aside aria-label='Resources'><div><x-list></x-list></div></aside>"
        if filename
        else "<article aria-label='Concerts'><x-list></x-list></article>"
    )
    page.route(
        "https://one.test/demo",
        lambda r: r.fulfill(
            content_type="text/html",
            body=layout
            + """
        <textarea>Unsent draft</textarea><span id=name>Wrong scope</span>
        <button onclick="document.title='sent'">Send</button>""",
        ),
    )
    page.goto("https://one.test/demo")
    page.evaluate(
        """filename => {
          const outer = document.querySelector('x-list').attachShadow({mode:'open'});
          outer.innerHTML = '<div><x-inner></x-inner></div>';
          const root = outer.querySelector('x-inner').attachShadow({mode:'open'});
          root.innerHTML = (filename ?
            '<div role=tree><div><div><div><button role=treeitem aria-selected=false>magnolia.py</button></div></div></div></div>' :
            '<button aria-pressed=false aria-labelledby=name><span id=name>Evening recital</span></button>') +
            '<input aria-label="Filter" value="Unshared"><input type=password>';
          root.querySelector('button').onclick = e => {
            document.title += 'clicked';
            e.currentTarget.focus();
            e.currentTarget.setAttribute(filename?'aria-selected':'aria-pressed',true);
          };
          for (const attrs of ['aria-hidden=true','inert=true','contenteditable=true',
                               'autocomplete=one-time-code','hidden=true','closed','pre']) {
            const host = document.createElement('div');
            const wrapper = document.createElement(attrs==='pre'?'pre':'div');
            if (attrs.includes('=')) wrapper.setAttribute(...attrs.split('='));
            wrapper.append(host);
            outer.append(wrapper);
            host.attachShadow({mode:attrs==='closed'?'closed':'open'}).innerHTML =
              '<button>Excluded</button>';
          }
        }""",
        filename,
    )
    page.focus("textarea")
    return "magnolia.py" if filename else "Evening recital"


def run(page, say, session, text):
    say(text)
    for _ in range(1500):
        if session.waiting not in ("network", "browser"):
            return
        page.wait_for_timeout(20)
        say()
    pytest.fail("Dialogue did not settle")


@pytest.mark.parametrize("filename", [True, False])
@pytest.mark.parametrize("local", [True, False])
def test_component(lab, filename, local):  # noqa: F811
    page, say, session, keys, calls = lab
    label = component(page, filename)
    if local:
        say("Click " + label)
        assert not calls
    else:
        script = Script([action(label), DONE])
        session = say.restart(script)
        run(page, say, session, "Iris, open " + label)
        rows = initial(script.calls[0])["rows"]
        assert (
            sum(r["label"] == label and "click" in r["operations"] for r in rows) == 1
        )
        assert all(
            s not in str(script.calls)
            for s in ("Excluded", "Unshared", "Unsent draft", "Wrong scope", '"Stop"')
        )
    assert page.title() == "clicked"
    assert page.locator("x-list button:focus").inner_text() == label
    assert page.input_value("textarea") == "Unsent draft" and not keys


def test_shadow_focus(lab):  # noqa: F811
    page, say, _, keys, _ = lab
    component(page, True)
    script = Script([action("Filter", "focus"), DONE])
    session = say.restart(script)
    run(page, say, session, "Iris, focus the filter input")
    assert page.locator("x-list input:focus").input_value() == "Unshared"
    say("Dictate blossom")
    assert "blossom" in page.input_value("x-list input:first-of-type")
    say("Cancel")
    assert page.input_value("x-list input:first-of-type") == "Unshared"
    page.focus("input[type=password]")
    count = len(script.calls)
    run(page, say, session, "Iris, open magnolia.py")
    assert len(script.calls) == count
    assert page.title() == "" and not keys


@pytest.mark.parametrize("local", [True, False])
def test_component_submit_asks(lab, local):  # noqa: F811
    page, say, session, keys, _ = lab
    page.route(
        "https://one.test/demo",
        lambda r: r.fulfill(
            content_type="text/html",
            body="""<form onsubmit="event.preventDefault();document.title='sent'"><x-post></x-post></form>
            <script>customElements.define('x-post',class extends HTMLElement{
              static formAssociated=true;
              constructor(){super();const i=this.attachInternals();
                const root=this.attachShadow({mode:'open'});
                root.innerHTML='<button type=submit>Post comment</button>';
                root.firstChild.onclick=()=>i.form.requestSubmit()}
            })</script>""",
        ),
    )
    page.goto("https://one.test/demo")
    if local:
        say("Click Post comment")
    else:
        session = say.restart(Script([action("Post comment"), DONE]))
        run(page, say, session, "Iris, share my comment")
    assert session.waiting == "reply" and page.title() == ""
    say("Yes")
    say()
    assert page.title() == "sent" and not keys
