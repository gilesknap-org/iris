---
name: iris-reload
description: Install, reload or switch the Iris build in Giles's live Chrome on ws03 without asking him to click anything, and prove which build Chrome is really running. Use whenever an Iris build is installed, reloaded, rolled back or turned on or off for live testing.
---

# Reload Iris yourself

Giles expects the testing agent to do this, not him. Get his agreement to the
switch first, and only install a reviewed SHA.

## Reload

Giles's T3 tab must be in front.

```sh
/usr/bin/python3 -W ignore .agents/skills/iris-reload/scripts/reload.py       # check only
/usr/bin/python3 -W ignore .agents/skills/iris-reload/scripts/reload.py --go  # about 30 s
```

It stops if the chat box holds unsent text. It waits for a pause in speech, turns
Iris off, opens Extensions > Manage extensions, presses Reload on the Iris card,
closes that tab, refreshes the T3 tab and turns Iris on. Other open tabs still
need Ctrl+R before Iris works in them. If it fails partway, look before retrying.

## Prove what is running

- **`build` in `turns.jsonl` is NOT proof.** The host reads it from
  `manifest.json` on disk, so it changes as soon as files are copied.
- Good proof: the last line of the script ("Chrome holds the installed worker.js
  True"), and the icon label while listening.
- Restarting Chrome is not enough. It kept a cached old `worker.js` on
  27 Dec 2026. Always press Reload.
- Expect one `controller.py` and one `pw-record`.

## Install files first

- Chrome loads `~/.local/share/iris1-combined-lab/extension`. Keep
  `~/.local/share/iris1-beta/extension` identical. The host, DB and log are in
  `~/.local/share/iris1-beta`. Never run `iris1/install` on it.
- With Iris off: check installed files equal the old SHA, copy them, the DB
  (SQLite backup API) and `turns.jsonl` to `~/.local/share/iris1-rollback-<sha>`,
  write files from `git show <sha>:iris1/...`, compare bytes, then reload.
- Keep his DB: commands, aliases, auto-send and screenshot settings.
- Host-only changes need Iris off and on. Extension changes need the reload.

## If Chrome's controls are invisible

AT-SPI sees only empty frames unless Chrome started with
`--force-renderer-accessibility`. Ask Giles to save drafts, then close Chrome
(SIGTERM to the main process) and start it with:

```sh
systemd-run --user --collect --unit=giles-chrome --setenv=WAYLAND_DISPLAY=wayland-0 \
  google-chrome --restore-last-session --force-renderer-accessibility
```
