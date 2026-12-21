"""Fictional, in-memory navigation. No browser or OS actions."""


class Demo:
    tabs = ("Workbench", "GitHub", "YouTube")
    threads = (
        ("Atlas", "Working", "PR 42", "terminal running"),
        ("Orchid", "Awaiting input", "review pending", "most recent"),
        ("Budget", "Idle"),
        ("Budget", "Working"),
    )
    choices = ("Settings", "Issues", "Find files", "Toggle sidebar")

    def __init__(self):
        self.tab = "Workbench"
        self.thread = 0
        self.previous = None
        self.panel = ""
        self.overlay = ""
        self.query = ""
        self.mark = ""
        self.sidebar = True
        self.history = []
        self.offset = 0

    def rows(self):
        if self.overlay:
            choices = (
                self.choices
                if self.overlay == "palette"
                else ["main.py", "README.md", "index.html"]
            )
            rows = [["overlay", self.overlay, self.query, "focused"]]
            for item in choices:
                if self.query.lower() in item.lower():
                    rows.append(
                        ["option", item]
                        + (["highlighted"] if self.mark == item else [])
                    )
        else:
            rows = [
                ["tabs", t] + (["current"] if self.tab == t else []) for t in self.tabs
            ]
            if self.tab == "Workbench":
                rows += [["toolbar", "Toggle sidebar"], ["toolbar", "Find files"]]
                if self.sidebar:
                    for i, row in enumerate(self.threads):
                        rows.append(
                            ["threads", *row]
                            + (
                                ["current"]
                                if i == self.thread
                                else ["previous"]
                                if i == self.previous
                                else []
                            )
                        )
            else:
                rows += [
                    ["link", x]
                    for x in (
                        ["Issues", "Pull requests"]
                        if self.tab == "GitHub"
                        else ["Subscriptions", "History"]
                    )
                ]
            if self.panel:
                rows.append(["view", self.panel])
        return {str(i): row for i, row in enumerate(rows, 1)}

    def apply(self, verb, key, note, rows):
        if rows != self.rows():
            raise ValueError("Stale")
        if verb == "palette":
            self.overlay, self.query, self.mark = "palette", "", ""
        elif verb == "dismiss":
            self.overlay = self.mark = self.query = ""
        elif verb == "filter":
            self.query, self.mark = note, ""
        elif verb == "highlight":
            self.mark = rows[key][1]
        elif verb == "scroll":
            self.offset = max(0, self.offset + (-1 if "up" in note.lower() else 1))
        elif verb == "back" and self.history:
            self.tab, self.thread, self.previous, self.panel = self.history.pop()
        elif verb in ("open", "select"):
            group, item = rows[key][:2]
            self.overlay = self.query = self.mark = ""
            if item == "Toggle sidebar":
                self.sidebar = not self.sidebar
            elif item == "Find files":
                self.overlay = "files"
            else:
                self.history.append((self.tab, self.thread, self.previous, self.panel))
                self.panel = ""
                if group == "tabs":
                    self.tab = item
                elif group == "threads":
                    self.previous, self.thread = (
                        self.thread,
                        next(i for i, t in enumerate(self.threads) if t[0] == item),
                    )
                else:
                    self.panel = item
        print(
            "Now",
            self.tab,
            self.threads[self.thread][0] if self.tab == "Workbench" else "",
            self.panel,
            self.overlay,
            self.mark,
            "scroll",
            self.offset,
            flush=True,
        )
