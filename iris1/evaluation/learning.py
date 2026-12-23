"""Opt-in real interpretation, synthetic controls and fake keyboard only."""

import os

import pytest

import haiku
from test_learning import demonstrate, finish
from test_local import lab  # noqa: F401

pytestmark = pytest.mark.skipif(
    os.getenv("IRIS_LIVE") != "1" or bool(os.getenv("CI")), reason="paid API"
)


@pytest.mark.parametrize(
    "case",
    [
        (
            "open file readme dot m d",
            "README.md",
            "PLAN.md",
            "open file plan dot md",
            "treeitem",
        ),
        (
            "open thread solar winds",
            "Solar Winds",
            "White Rose",
            "open thread white rose",
            "tab",
        ),
        (
            "open issue one hundred and fifty",
            "Issue #150: Garden 1 test",
            "Issue #153: Blue sky",
            "open issue one hundred and fifty three",
            "button",
        ),
        (
            "open request one fifty",
            "Request #150: Harbour",
            "Request #153: Cedar",
            "open request one five three",
            "treeitem",
        ),
        (
            "show entry one five zero",
            "Entry 150 — History",
            "Entry 153 — News",
            "show entry one fifty three",
            "tab",
        ),
        ("open issue 42", "Issue #42", "Issue #58", "open issue 58", "button"),
    ],
)
def test_parameter(lab, case):  # noqa: F811
    demonstrate(lab, haiku.post, *case)


def test_fixed(lab):  # noqa: F811
    page, say, _, keys, _ = lab
    session = say.restart(haiku.post)
    page.evaluate("file.innerText='Files'")
    say("Iris learn open files")
    page.click("#file")
    finish(page, say)
    assert session.trace[-1].startswith("fixed")
    assert not session.store.steps("https://one.test", "open other") and not keys


def test_search(lab):  # noqa: F811
    from test_learning import search_demo

    search_demo(lab, haiku.post)
