# Iris 1 local lab · M2

This Linux trial recognizes speech and acts locally on ordinary HTTP and HTTPS
pages. It has no model client or network fallback. Unresolved commands get a
retry hint. Use disposable pages for testing. Enabling the live listener can
insert text, activate controls and issue real desktop keys.

## Install and start

Use Python 3.11+, uv, curl, PipeWire with /usr/bin/pw-record and a Chromium
browser. From this directory run

```sh
./install
~/.local/share/iris1-m2-lab/start
```

Set IRIS1_BROWSER to a Chrome for Testing or Chromium executable when running
the installer to override google-chrome. If using a separate sandbox helper,
set CHROME_DEVEL_SANDBOX to its absolute path at install time. The installer
downloads and checks about 633 MiB of [Parakeet](https://huggingface.co/csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8)
and [Silero VAD](https://huggingface.co/csukuangfj/vad) files. Close the lab
and rerun the installer after editing the code.

The launcher selects the M2 user-data directory. If the browser ignores
--load-extension, enable developer mode at chrome://extensions in that
window and load the unpacked directory printed by the installer. Confirm
the ID matches and pin Iris 1 Local Lab. Its profile-local native host
registration allows only that ID. M2 has its own venv, models, extension
and SQLite database. Reinstallation keeps M2 data. There is no migration.

Disconnect M1 and RC2 before listening. Standby still listens. M2 locks out
a second M2 listener. Switching between builds is manual.

## Try the controls

1. Click the toolbar icon and wait for ON. Say “Help”, then “Stop” or click
   Stop. “Iris off” and “Iris stop” enter standby. Click or say “Iris”,
   “Hey Iris” or “Iris on” to wake. “Iris help” works directly from standby.
2. Say “Next tab”, “Previous tab”, “Click Settings”, “Focus Search”,
   “Select Details” or “Toggle Filters”. Named commands try compatible
   visible controls by exact name, whole words, then a clear fuzzy match.
   Ambiguous targets stay untouched. Numbered choices are deferred to M3.
3. “Hide side chat” and “Close side chat” need a named pane with a linked
   disclosure control or native details element. “Toggle side chat” can
   reopen it. “Focus main editor”, “Main pane”, “Return to main chat” and
   “Go to main chat” move focus without hiding a pane. “Go to side chat”
   needs a visible editor in that named pane. “Goto” and “go-to” work too.
   Iris considers eligible editors across the page, including those outside
   the main landmark. It focuses a sole candidate directly. When several
   compete, Iris suggests an editor only if exactly one has been used,
   regardless of when it appeared. Check the highlight and say “Yes” to
   focus it or “Cancel” to leave focus alone. Hiding a pane never asks a
   question. With competing editors, it restores only an editor you confirmed
   in the same unchanged page context during this session. Header and search
   fields are excluded. If main focus is unresolved,
   click or focus the intended editor before dictating or sending. Use
   “Recover draft” for speech held back during that ambiguity. A page that
   recreates its editors must preserve its own drafts.
4. Returning to a rich-text editor restores only the caret at the active
   end of the previous selection. If the draft changed or the position is
   gone, Iris places the caret at the end. While you stay in the editor,
   dictation replaces the live selection.
   Dictate ordinary prose at the caret. Say “Dictate next tab” for literal
   text beginning with commands. “Dictate stop” inserts “stop”. On failed
   or uncertain insertion, check the editor first, then focus a safe editor
   and say “Recover draft”. This also recovers speech interrupted during capture, newest first. Recovery never starts auto-send.
   Disconnecting clears recovery data.
5. “Press Tab”, “Hit B”, “Press Control C”, “Escape”, “Undo” and “Redo”
   request a key. Bare “Tab”, “B” and “Control C” are prose unless mapped.
   The Linux virtual keyboard requires evdev and existing access to uinput.
   Without it, insertion remains available and keys and sending are unavailable.
6. “Send it” requests Enter once in the currently focused nonempty editor,
   including a typed or edited draft. Enter's effect depends on the page.
   Right-click the toolbar icon while listening to enable **Auto-send after
   two seconds**. It starts off. Only verified insertion starts the timer. Speech begun before the insertion acknowledgement prevents that timer.
   Editing, leaving, Escape or starting another utterance cancels it.
   Try “Wait”, “Hold on”, “Cancel send” or “Stop”.
7. For an unclear button, submission or a key needing permission, review
   the local preview. Say “Yes” or “OK” to approve, “No”, “Cancel” or
   “Back” to decline, or “Wait” and “Resume” to pause and continue within
   30 seconds. Stop invalidates pending steps. Completed effects remain.
8. Click the icon while awake to disconnect. A lost connection shows !.
   Click again for a clean session. Close the lab before returning to RC2.

## State and boundaries

Python owns the ordered matcher, local questions and serial requests. The
worker uses one Native Messaging port. At speech onset it binds the active
tab, document and focus. Each step checks its request and target. Editor
values used to validate actions stay in the document. The last check and
delivery of a Linux key cannot be atomic. A missing acknowledgement never
triggers an automatic retry.

Only settings and scoped exact aliases persist in iris.sqlite3. Tests seed
an alias in a disposable database and reopen it before selecting another
tab. To try that mapping in an idle lab, use the intended origin in place
of the fixture origin below. This is manual seeding. Learning is deferred.

```sql
INSERT INTO aliases(scope, phrase, command)
VALUES ('https://one.test', 'tab forward', 'next_tab');
```

## Checks without a microphone

Use an idle M2 lab after installation. Tests need libespeak-ng.so.1 and
ffmpeg. From this directory run

```sh
python=~/.local/share/iris1-m2-lab/venv/bin/python
uv pip install --python "$python" pytest playwright==1.66.1
"$python" -m playwright install chromium
"$python" -m pytest -q
```

The disposable profiles intercept fixture pages and invoke the toolbar
handler. Test hosts substitute pipes for pw-record and fake all keys.
Synthetic PCM exercises recognition, wake controls and reconnect. Scripted
speech also crosses the native port. Adapter tests drive the real worker
and content scripts with a scripted controller boundary, counting calls and
using original speech for a simulated dictation decision. No live send,
desktop input, browser history or cloud service is needed.
