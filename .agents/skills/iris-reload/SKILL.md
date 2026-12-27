---
name: iris-reload
description: Install, reload or switch the Iris build in Giles's live Chrome on ws03 without asking him to click anything, and prove which build Chrome is really running. Also how to run live tests with Giles. Use whenever an Iris build is installed, reloaded, rolled back, turned on or off, or tested live.
---

# Reload Iris yourself

Giles expects the testing agent to do this, not him. Get his agreement to the
switch first, and only install a reviewed SHA.

## Reload

Giles's T3 tab must be in front.

```sh
/usr/bin/python3 -W ignore .agents/skills/iris-reload/scripts/reload.py       # check only
/usr/bin/python3 -W ignore .agents/skills/iris-reload/scripts/reload.py --go  # about 30 s
/usr/bin/python3 -W ignore .agents/skills/iris-reload/scripts/reload.py --icon  # on, off or wake
```

Tell Giles before `--go`, so he stops talking. It stops if the chat box holds
unsent text. It waits until Iris has logged nothing for 6 s, turns Iris off, opens
Extensions > Manage extensions, presses Reload on the Iris card, closes that tab,
refreshes the T3 tab and turns Iris on. Other open tabs still need Ctrl+R before
Iris works in them.

If it fails partway, look at what is on screen before retrying. Iris is probably
off: put the T3 tab in front and turn it on with `--icon`.

## Prove what is running

- **`build` in `turns.jsonl` is NOT proof.** The host reads it from
  `manifest.json` on disk, so it changes as soon as files are copied.
- The script checks that Chrome holds the installed `worker.js` and fails if not.
  That proves the build only if `worker.js` differs from the previous build.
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

## Test live with Giles

1. Install the build and check what Chrome is really running, as above.
2. Turn on Debug mode in Iris Options if the build has it. Check dictation first.
3. Give Giles one test at a time: what to say and what should happen. Do every
   click and setting yourself.
4. After each test, read the debug log before saying what happened. Without a log,
   say that you are guessing. Ignore background speech.
5. Record the result and build SHA on the matching issue. Leave out his dictation,
   page contents and raw logs.
6. Leave product fixes to other threads. Keep the build stable until he agrees to
   a switch.

## If Chrome's controls are invisible

AT-SPI sees only empty frames unless Chrome started with
`--force-renderer-accessibility`. Ask Giles to save drafts, then close Chrome
(SIGTERM to the main process) and start it with:

```sh
systemd-run --user --collect --unit=giles-chrome --setenv=WAYLAND_DISPLAY=wayland-0 \
  google-chrome --restore-last-session --force-renderer-accessibility
```
