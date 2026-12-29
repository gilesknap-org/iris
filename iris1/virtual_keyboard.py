"""One bounded Linux virtual keystroke per local Iris request."""

import string
import time

MODIFIERS = {"Alt": "LEFTALT", "Ctrl": "LEFTCTRL", "Shift": "LEFTSHIFT"}
KEYS = {
    key: key.upper()
    for key in [
        *string.ascii_uppercase,
        *string.digits,
        *(f"F{i}" for i in range(1, 13)),
        "Tab",
        "Enter",
        "Backspace",
        "Space",
        "Delete",
        "Home",
        "End",
        "PageUp",
        "PageDown",
    ]
}
KEYS.update(Escape="ESC", Equal="EQUAL", Minus="MINUS")
for direction in ("Left", "Right", "Up", "Down"):
    KEYS["Arrow" + direction] = direction.upper()
SENSITIVE = {"Ctrl+W", "Ctrl+Q", "Ctrl+Shift+W", "Ctrl+Shift+Q", "Alt+F4", "Ctrl+F4"}


SENSITIVE.update(
    prefix + "Arrow" + direction
    for prefix in ("Alt+Ctrl+", "Alt+Ctrl+Shift+")
    for direction in ("Left", "Right", "Up", "Down")
)


def risky_key(key):
    return key in SENSITIVE or key.split("+")[-1] in (
        "Enter",
        "Delete",
        "Backspace",
        "Space",
    )


class Keyboard:
    def __init__(self):
        import evdev

        self.codes = {
            label: getattr(evdev.ecodes, "KEY_" + name)
            for label, name in (MODIFIERS | KEYS).items()
        }
        self.event = evdev.ecodes.EV_KEY
        try:
            self.device = evdev.UInput(
                {self.event: list(self.codes.values())}, name="Iris keyboard"
            )
        except evdev.uinput.UInputError as error:
            raise OSError("Cannot open virtual keyboard") from error

    def press(self, request):
        key = request["key"]
        *mods, base = key.split("+")
        if (
            base not in KEYS
            or mods != [name for name in MODIFIERS if name in mods]
            or (
                {"Alt", "Ctrl"} <= set(mods)
                and (base == "Delete" or base.startswith("F") and len(base) > 1)
            )
            or (key in SENSITIVE and request.get("confirmed") is not True)
        ):
            return "blocked"
        # Do not replay a queued command after recognition stalled or focus moved.
        if not 0 < request["expires"] - time.time_ns() // 1_000_000 <= 250:
            return "expired"
        held = []
        try:
            for name in [*mods, base]:
                code = self.codes[name]
                self.device.write(self.event, code, 1)
                held.append(code)
                self.device.syn()
            time.sleep(0.02)
        finally:
            for code in reversed(held):
                self.device.write(self.event, code, 0)
                self.device.syn()
        return "pressed"
