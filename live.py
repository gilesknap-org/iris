"""Read only the approved local T3 surface."""

import re

import gi

gi.require_version("Atspi", "2.0")
from gi.repository import Atspi as A
from gi.repository import GLib

LABELS = {
    "Settings",
    "Issues",
    "Pull requests",
    "Usage",
    "Toggle main sidebar",
    "Toggle terminal drawer",
    "Toggle right panel",
    "Maximize panel",
    "Hide file explorer",
    "Show file explorer",
    "New thread",
    "Command palette",
    "Search threads",
    "Toggle sidebar",
    "Show rendered markdown",
    "Disable word wrap",
}


def documents(node):
    role = node.get_role_name()
    if role == "document web":
        yield node
    elif role not in ("page tab list", "page tab"):
        for child in node:
            if child:
                yield from documents(child)


def rect(node):
    e = node.get_extents(A.CoordType.SCREEN)
    return e.x, e.y, e.width, e.height


def capture():
    # Drain accessibility events queued while the CLI was running.
    context = GLib.MainContext.default()
    while context.pending():
        context.iteration(False)
    try:
        return read_window()
    except (TypeError, IndexError, AttributeError, GLib.Error):
        raise ValueError("T3 layout changed or inaccessible. Retry.") from None


def read_window():
    docs = [
        d
        for app in A.get_desktop(0)
        if app.get_name() == "Google Chrome"
        for frame in app
        if frame.get_state_set().contains(A.StateType.ACTIVE)
        for d in documents(frame)
    ]
    if len(docs) != 1:
        raise ValueError("Focus the approved T3 Chrome window")
    (doc,) = docs

    def check():
        doc.clear_cache()
        if not (
            doc.get_document_attributes()
            .get("URI", "")
            .startswith("http://127.0.0.1:3773/")
            and doc.get_name().endswith("T3 Code (Beta)")
        ):
            raise ValueError("Expected the local T3 page")

    check()

    # Inspect portal roles only, never overlay text, inputs or conversation content.
    def overlay(node, depth):
        role = node.get_role_name()
        if role in (
            "dialog",
            "alert dialog",
            "menu",
            "list box",
        ) or node.get_state_set().contains(A.StateType.MODAL):
            return True
        return (
            depth
            and role in ("section", "panel", "document web")
            and any(overlay(child, depth - 1) for child in node)
        )

    if overlay(doc, 6):
        raise ValueError("Overlay detected. Live proposals paused.")
    root = doc[0][0]
    nav, main = root[1], root[2]
    if (
        nav.get_name() != "Threads"
        or nav.get_attributes().get("xml-roles") != "navigation"
    ):
        raise ValueError("Threads sidebar unavailable")
    rows = {}
    paths = []

    def scan(node, group, bounds, depth):
        node.clear_cache()
        role = node.get_role_name()
        if role in ("button", "toggle button"):
            x, y, w, h = rect(node)
            left, top, width, height = bounds
            if min(w, h) < 10 or not (
                left <= x + w / 2 < left + width and top <= y + h / 2 < top + height
            ):
                return
            name = node.get_name()
            state = []
            match = re.fullmatch(
                r"(Iris|Dexter)(?: · | — ).+?(?:, (Working|Idle|Awaiting input|Needs input))?, (?:Iris|dexter)",
                name,
            )
            if group == "sidebar" and match:
                name, status = match.groups()
                group = "threads"
                if status:
                    state.append(status)
                if node.get_attributes().get("current") == "page":
                    state.append("current")
            elif not (
                name in LABELS
                or re.fullmatch(r"(Working|Settled|Awaiting input) \d+", name)
            ):
                return
            if node.get_state_set().contains(A.StateType.FOCUSED):
                state.append("focused")
            rows[str(len(rows) + 1)] = [group, name, *state, [x, y, w, h]]
            paths.append(node.path)
        elif depth and role in ("section", "list", "list item", "landmark", "panel"):
            for child in node:
                scan(child, group, bounds, depth - 1)

    scan(nav, "sidebar", rect(nav), 5)
    scan(main[0][0], "toolbar", rect(doc), 2)
    scan(root[5], "toolbar", rect(doc), 1)
    for region in main[0]:
        if region.get_role_name() == "landmark" and region.get_name().startswith(
            "Workspace panel:"
        ):
            scan(region, "workspace", rect(doc), 1)
    check()
    if not rows:
        raise ValueError("No known controls")
    return (doc.path, paths), rows
