"""Exercise rendered feedback, including the extension's closed shadow roots."""

from test_dialogue import ASK, DONE, Script, action, trial  # noqa: F401
from test_local import lab  # noqa: F401


def visible_text(page):
    page.wait_for_timeout(80)
    client = page.context.new_cdp_session(page)
    try:
        nodes = client.send("Accessibility.getFullAXTree")["nodes"]
        return "\n".join(
            node["name"]["value"]
            for node in nodes
            if node["role"]["value"] == "StaticText"
        )
    finally:
        client.detach()


def test_feedback(trial):  # noqa: F811
    page, say, session, keys, run = trial
    session.transport = Script(
        [
            action("Open shelf"),
            DONE,
            ("fail", {"reason": "v12e4\ninternal error " * 40}),
            ASK,
            ("answer", {"message": "The club opens at noon."}),
        ]
    )
    assert not run("Iris open the shelf")["toast"]
    assert "Finished" not in visible_text(page)
    page.set_viewport_size({"width": 240, "height": 640})
    state = run("Iris open the missing item")
    assert state["state"] == "listening" and state["toast"] == "I can’t do that."
    toast = page.get_by_role("status").filter(has_text=state["toast"])
    toast.wait_for(timeout=1000)
    assert toast.evaluate("""e=>e.innerText==='I can’t do that.' &&
        e.getBoundingClientRect().right<=innerWidth && e.clientHeight<44""")
    assert "v12e4" not in visible_text(page)
    page.set_viewport_size({"width": 900, "height": 720})
    assert run("Iris which club?")["state"] == "question"
    page.wait_for_timeout(4100)
    text = visible_text(page)
    assert "Which test" in text and "Speak your reply" in text
    assert not toast.count()
    assert run("The second")["help"] == "Answer shown"
    assert not keys and not any(f.get("op") == "insert" for f in say.frames)
    assert not run("Press Tab")["toast"]
    page.wait_for_timeout(4100)
    assert "club opens" in visible_text(page)
    run("Stop")
    assert "club opens" not in visible_text(page)
    session.transport = Script([ASK])
    run("Iris help me")
    session.timeout(session.step)
    state = run()
    assert state["state"] == "listening" and state["toast"] == "Request timed out."
    assert "Which test" not in visible_text(page)
    page.wait_for_timeout(4100)
    assert "timed out" not in visible_text(page)
    run("Recover draft")
    run("Dictate fresh words")
    assert "fresh words" in page.evaluate("draft.value || draft.innerText")


def test_learning_feedback(lab):  # noqa: F811
    page, say, session, _, _ = lab
    session.store.disable("https://one.test", True)
    page.route(
        "**/demo",
        lambda r: r.fulfill(
            content_type="text/html",
            body='<button onclick="document.title+=1">Explore</button>',
        ),
    )
    page.goto("https://one.test/demo")
    say("Iris learn find books")
    page.click("button")
    assert "1. Explore" in visible_text(page)
    say("Iris done")
    assert "Save as fixed" in visible_text(page)
    say("Save")
    assert not say("Iris find books")["toast"]
    assert page.title() == "11"
    assert visible_text(page) == "Explore"


def test_failure_race_and_approval(lab):  # noqa: F811
    page, say, _session, keys, _ = lab
    page.focus("#editor")
    assert say("Recover draft")["toast"] == "No saved draft."
    page.wait_for_timeout(1900)
    assert say("Scroll nonexistent pane down")["toast"]
    page.wait_for_timeout(2300)
    assert "Pane not found." in visible_text(page)
    assert say("Click Approve")["state"] == "question"
    page.wait_for_timeout(2000)
    assert "Say Yes to approve" in visible_text(page)
    say("Cancel")
    assert "Say Yes to approve" not in visible_text(page)
    assert not keys and not page.locator("button[data-done]").count()
