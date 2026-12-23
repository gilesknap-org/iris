# Iris 1.0.0 Beta 3 (v1.0.0-beta.3)

Chrome shows this build as version 1.0.0.168.

Commands finish silently. A failure shows one short line for four seconds.
Dictation is available immediately. Questions and approvals take the next
reply until answered, cancelled or timed out after 30 seconds. Requested
answers stay in the current document until Stop, replacement or disconnect.
Help, questions and lessons take priority while open.

## Learned commands

Say “Iris help learned commands” directly or say “Learned commands” in
Help. The list is local to this site. Say the whole phrase, replacing
[number] or [value] with your own words. Examples use invented values.
Say “Next” or “Previous” to scroll, “Back” for all topics or “Stop” to
close Help before using a command.

## Teach a command

Say “Iris learn open files”, then click the controls in order. Watch the
top-centre strip for accepted steps. Stay in one document. Say “Iris done”.
Iris asks Haiku once to interpret the phrase and recorded roles and labels.
No page snapshot, editor text or search contents accompany that request.
A local-only site or unavailable service gets a fixed command instead.

Check the interpretation. Say “Save”, “Save as fixed”, “Retry” to demonstrate
again or “Cancel” to keep the previous route. Save replaces the exact phrase
on this origin. After restarting, say “Iris open files”. Replay uses no model.
It starts at the furthest available step and briefly waits for later controls.
Active toggles are skipped. A missing control stops replay. Check the result
yourself. Use “Dictate …” to insert a phrase literally.

For a variable, teach “Iris learn open file README dot M D” and select
README.md. Look for “open file [value]” before saving. Try “Iris open file
PLAN dot M D”. One trailing value may occur in several control names.
An exact phrase wins over a template. After both miss, an addressed
“Iris open …” or “Iris show …” may match one unique learned navigation
route with open/opened, show/showed or an added or missing final s on a
word. Numbers and template arguments stay unchanged. Say the exact phrase
for searches, ordinary buttons and reviewed actions. A dedicated search input can be
demonstrated by typing, then selecting the result. On replay only an empty
search field can receive the spoken query, with approval. Fixed commands
omit search typing. Iris never captures the query from the editor.
For a numbered destination, look for “[number] (title may vary)” at review.
Say “one hundred and fifty”, “one fifty” or “one five zero” for 150.
Iris requires one matching label prefix and whole number in the same role
and region. The following title can change. Re-teach an old fixed command
to enable this. Intermediate menu openers can survive a region name change.
When several match, Iris prefers the recorded region, then a unique matching
region role. Final destinations still require the original context. Duplicate,
unlabelled or long controls, virtual lists and full page loads can interrupt
a route. A press-only menu must accept a synthetic mouse or pointer event.
Stop cancels without undoing clicks.

This Linux beta recognizes speech locally. Unresolved commands can send
speech and visible page context to Anthropic. Use disposable pages and
synthetic text. The live listener can insert text, activate controls and
issue real desktop keys.

The toolbar shows ZZ for standby, ON for listening, … for processing,
? for a question and ↵ during the two-second send delay. Say “Wait” to
keep the draft. Say “Help” for an overview, “Help drafts” or another
topic title for details. While Help is open, speech only controls Help.
Back returns to the overview or dismisses it from there. Stop or Cancel
dismisses either view. Speak the next command after dismissal.

## Install and start

Use Python 3.11+, uv, curl, PipeWire with /usr/bin/pw-record and a Chromium
browser. A C compiler and Linux kernel headers are needed to build evdev.
Unresolved commands need `CLAUDE_API_KEY` in `~/.env`. From this directory run

```sh
./install
~/.local/share/iris1-beta/start
```

Set IRIS1_BROWSER to a Chrome for Testing or Chromium executable when running
the installer to override google-chrome. If using a separate sandbox helper,
set CHROME_DEVEL_SANDBOX to its absolute path at install time. The installer
downloads and checks about 633 MiB of [Parakeet](https://huggingface.co/csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8)
and [Silero VAD](https://huggingface.co/csukuangfj/vad) files. Close the beta
window and rerun the installer after editing the code.

The beta lives under `~/.local/share/iris1-beta/`. It keeps
`profile/`, `extension/`, `venv/`, `models/` and `iris.sqlite3` there. The
orange and turquoise icon identifies this build. Check the extension name
before connecting.

The launcher selects the beta user-data directory. If the browser ignores
--load-extension, enable developer mode at chrome://extensions in that
window and load the unpacked directory printed by the installer. Confirm
the ID matches and pin Iris 1 Beta. Its profile-local native host
registration allows only that ID. The beta has its own venv, models, extension
and SQLite database. Reinstallation keeps its data. Settings and data from
Beta 1 or other builds are not migrated, so turn on **Keep this site local
only** again for private sites.

Disconnect any other Iris build before listening, including Beta 1. Standby
still listens. This build only locks out a second copy of itself. Switching between builds is manual.

## Known limits

- Unfamiliar wording often fails or gets a question. Rephrase it using the
  names shown on the page.
- “Show me the linked issues” can ask a question or open the wrong item.
  “Open linked items” is more reliable but has also failed.
- “Click …” can refuse a correct button when your words differ from its
  label, for example “Click log in” for “Sign in”.
- Moving the pointer usually fails, and some paraphrased requests work less
  well than in Beta 1. Say “Scroll Notices down”, not “move Notices down”.
- Iris can open a section to answer a question, then finish without showing
  the answer. Ask again once the section is open.
- “Cancel” after an answer can also remove your latest unchanged dictation.
  Use Undo in the editor to restore it.
- Iris can report success when the result is wrong. Check the page.
- A command without “Iris” in front can be taken as dictation.

## First trial

The installed launcher uses a dedicated profile, extension and host
`org.gilesknap.iris1_beta`. To use Playwright’s Chromium build
instead of Google Chrome, adjust the version in this path and run these
commands here while the beta is closed.

```sh
CHROME_DEVEL_SANDBOX=/opt/google/chrome/chrome-sandbox \
IRIS1_BROWSER="$HOME/.cache/ms-playwright/chromium-1260/chrome-linux64/chrome" ./install
~/.local/share/iris1-beta/venv/bin/python trial.py
```

Leave the loopback fixture running. In another terminal run
`~/.local/share/iris1-beta/start`, then open
[Garden club practice](http://127.0.0.1:18763/) in that window. The page
has no submit action. Use Ctrl+C in the fixture terminal when finished.

1. After disconnecting other listeners, click the Iris icon, leave auto-send
   off, and focus Notes. Try “Dictate next test”. It should insert locally.
2. Say “Next test” and “Help me” separately. These can reach Haiku. If it
   asks for clarification, try “I was writing” and “Yes please”. Only
   the original words should appear if it chooses dictation. Live responses vary.
3. Try “Iris describe the news” while the update count changes and “Open
   the seed catalogue”. Check for the vegetables under Resources. Try
   “Click Schedule” and “number two” if asked. The choice may take
   effect immediately. If Haiku asks for approval, review the control
   before consenting. Try “Back”, “Cancel”, “Cancel all”, “Hold on”,
   “Resume” and a 30-second timeout on separate questions.
4. Right-click the toolbar icon and enable **Keep this site local only**.
   “Iris describe the news” should now explain the restriction locally.
   This setting persists for that origin. Disconnect before switching back.

The native host automatically keeps the last 50 question and completion
records on this computer. Read them hands-free from an agent shell with

```sh
tail -n 12 ~/.local/share/iris1-beta/turns.jsonl
```

The owner-only file contains UTC time, build, route, ordered tool names
with model timings, call counts, action receipts,
outcome and fixed error codes. Elapsed milliseconds include reply waits
and browser work, excluding recognition and queue time. An empty actions
list means no tracked action was dispatched. A preview awaits confirmation,
satisfied means no change was needed, and dispatched means the browser
called click without verifying its effect. A missing_receipt (no reply),
empty_receipt (empty object) or unverified result cannot establish delivery.
No speech, arguments, page content, URLs, images or credentials are logged.

**Use disposable data for this trial.** An explicit “Click …” with one
clear local match runs immediately. Ambiguous matches do not trigger a
local click. Haiku decides when to clarify or request approval for ordinary
clicks, state changes and shortcuts. Iris honors those requests. On either
path a plain JavaScript button may delete data or send a message immediately.

Iris always asks before activating form submit or reset controls, including
default submit buttons, image submits and controls associated with a form
elsewhere on the page. Risky keys still require approval. Iris previews
Haiku-authored text because it can replace existing text. Dictation keeps
your original words.

Iris shows nearby context to help you choose, but it does not check
whether surrounding text changed. If a
page reuses the same button for another item without changing the button’s
label or destination, saying “Yes” may act on the new item. If the item
changes while you are deciding, say “Cancel” and ask again.

## Cloud boundary

Only the Python host reads `CLAUDE_API_KEY` from `~/.env` at request time.
It uses HTTPS to Anthropic Messages with `claude-haiku-5-5`. Missing keys,
service failures and timeouts appear locally. Each unresolved task starts
one conversation with original speech, filtered page rows and known
navigation commands. This includes rendered offscreen controls and text.
Rows point to their parents. Long runs of offscreen siblings show both ends
and a count. Haiku can inspect that subtree, page through large observations
or scroll a virtual list. Offscreen actions scroll and recheck the target.
A rejected target or operation gets one correction before dispatch.
Temporary search focus returns to the original visible editor on the same
page if the search field still has focus when the turn ends. Natural replies and tool receipts can
follow. Audio, editor contents and local confirmation answers stay local.
Incognito, disabled origins and protected focus block cloud requests.
Filtering cannot identify all private material. Disable cloud access on
private sites. Even prose beginning “Next …” may reach Haiku before
it decides to dictate. Use “Dictate …” to keep that speech local.

The adapter offers click, focus, set_state, scroll, previewed type, known
navigation commands and keys when available. An observation replaces old
handles. Haiku can mark a final navigation click for a quiet finish on
dispatch. Intermediate actions can request fresh rows for the next step. Iris suppresses repeat clicks on the same role and name within
that request. Missing receipts and reviewed clicks stop the
request. Check the page before repeating a consequential action.
Each request allows 12 conversation steps and each wait lasts at most 30 seconds.
Haiku uses ask to request speech. Final answers close the dialogue immediately.
Only answer when Iris says it is waiting. Leave auto-send off during trials.
Stop invalidates pending work and queued speech. A new “Iris, …” command
or explicit dictation takes priority. Other speech waits in order with
its original target. Answers belong to the question active at speech onset.
Extra speech during reply processing stays local as a held draft.
Use “Recover draft” to retrieve held words before disconnecting. Completed
effects and data already sent to the service cannot be recalled.

## Panes and optional vision

“Scroll down”, “Scroll to top” and “Scroll to the bottom” use the largest
visible vertical scrolling region, falling back to the document. Try
“Scroll the right pane up”, “Scroll the sidebar to the bottom” or
“Scroll Notices down”. Iris uses headings, accessible names, landmarks and
the horizontal third containing the pane’s centre. Missing or competing
matches give a retry hint. A limit stops that pane. Focus and selection
stay put. A question or review takes priority over page scrolling.
A completed answer takes an unqualified scroll only if the answer overflows.
Try “Scroll Notices pane down” or “Scroll the main conversation down”.
An exact name takes precedence over a generic description.

For “Resize the right pane”, Haiku can request CSS width or height changes.
Iris measures the result and restores an ineffective inline override.
A page with an accessible separator may also accept a synthetic pointer
drag. Iris reports the separator and adjacent elements’ bounds. A move
delivers a pointer event to the specified element. Synthetic events cannot
move the desktop pointer or reproduce native hover. Pages that require
trusted input or use custom drag handles may need manual adjustment.
Iris does not learn resize preferences in this build.

**Allow masked screenshots for Haiku** in the toolbar context menu starts
off. Enabling it persists across tasks and restarts. Each capture requires
a model request and Chrome’s temporary activeTab grant for the current
page. Clicking the toolbar icon to connect on that page grants access.
When access is absent, layout changes during capture or Chrome limits
capture frequency, Haiku can continue using the DOM. Iris also declines
out-of-flow generated text and images too large for the native connection
(1 MiB including base64 encoding and message overhead). Uncheck the option
during a task to refuse subsequent requests.

A counted indicator appears for each share. The worker masks text runs,
editors, frames and media locally, leaving layout and colours visible.
The model receives a PNG with view ID and pixels per CSS pixel on the
next call only. Iris does not save images or include them in subsequent
conversation history. Masking cannot guarantee privacy on arbitrary
dynamic pages. Keep sharing off for private material and use the site
restriction to prevent all model calls.

## Try the controls

1. Click the toolbar icon and wait for ON. Say “Help”, then “Stop” or click
   Stop. “Iris off” and “Iris stop” enter standby. Click or say “Iris”,
   “Hey Iris” or “Iris on” to wake. “Iris help” works directly from standby.
2. Say “Next tab”, “Previous tab”, “Click Settings”, “Focus Search”,
   “Select Details” or “Toggle Filters”. Named commands try compatible
   visible controls by exact name, whole words, then a clear fuzzy match.
   Ambiguous targets can produce numbered choices through Haiku.
3. “Hide side chat” and “Close side chat” need a named pane with a linked
   disclosure control or native details element. “Toggle side chat” can
   reopen it. “Focus main editor”, “Main pane”, “Return to main chat” and
   “Go to main chat” move focus without hiding a pane. “Go to side chat”
   needs a visible editor in that named pane. “Goto” and “go-to” work too.
   “Switch to” and “Switch from … to” focus an exactly named visible
   editor or the editor of a matching pane. Opening a pane alone can leave
   focus where it was.
   “Focus” prefers a matching editor over a toggle with the same name.
   A pressed button matching a region’s name or heading identifies an
   active panel. If the only editor outside such panels is a multiline
   editor in the main landmark, Iris uses it for main focus. Otherwise it considers eligible
   editors across the page. It focuses a sole candidate directly. When several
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
   Recovery data exists only in the current session. Disconnecting or
   losing the connection clears it. Reconnecting starts with no held drafts.
5. “Press Tab”, “Hit B”, “Press Control C”, “Escape”, “Undo” and “Redo”
   request a key. Bare “Tab”, “B” and “Control C” are prose unless mapped.
   Ordinary shortcuts such as Ctrl+A, Ctrl+F, Ctrl+V and navigation keys
   run directly. Enter, Space, Delete, Backspace and close or quit shortcuts
   require confirmation. Blocked system chords remain unavailable.
   The Linux virtual keyboard requires evdev and existing access to uinput.
   Without it, insertion remains available and keys and sending are unavailable.
6. “Send it” requests Enter once in the currently focused nonempty editor,
   including a typed or edited draft. Enter's effect depends on the page.
   Right-click the toolbar icon while listening to enable **Auto-send after
   two seconds**. It starts off. Only verified insertion starts the timer. Speech begun before the insertion acknowledgement prevents that timer.
   Editing, leaving, Escape or starting another utterance cancels it.
   “Wait”, “Hold on” and “Cancel send” keep the text. During the delay or
   afterwards, “Cancel” removes consecutive unchanged dictation at the
   same caret, leaving surrounding text alone. Moving focus, editing or
   sending ends that run. “Cancel all” asks before clearing the focused
   field, including typed text and search queries. Check the highlight
   and say “Yes” to clear. During a question, either cancellation dismisses
   the question and leaves the field alone.
7. For a form action, Haiku approval request, text edit or risky key, review
   the local preview. Say “Yes” or “OK” to approve, “No”, “Cancel” or
   “Back” to decline, or “Wait” and “Resume” to pause and continue within
   30 seconds. Stop invalidates pending steps. Completed effects remain.
8. Click the icon while awake to disconnect. A lost connection shows !.
   Click again for a clean session.

## State and boundaries

Python owns the ordered matcher, local questions and serial requests. The
worker uses one Native Messaging port. At speech onset it binds the active
tab, document and focus. Each step checks its request and target. Editor
values used to validate actions stay in the document. The last check and
delivery of a Linux key cannot be atomic. A missing acknowledgement never
triggers an automatic retry.

Settings, scoped aliases, learned phrases, templates and semantic steps persist in iris.sqlite3. Tests seed
an alias in a disposable database and reopen it before selecting another
tab. To try that mapping in an idle lab, use the intended origin in place
of the fixture origin below. This is manual seeding.

```sql
INSERT INTO aliases(scope, phrase, command)
VALUES ('https://one.test', 'tab forward', 'next_tab');
```

## Checks without a microphone

Install first and leave the beta closed. Tests need libespeak-ng.so.1 and
ffmpeg. From this directory run

```sh
python=~/.local/share/iris1-beta/venv/bin/python
uv pip install --python "$python" pytest playwright==1.66.1
"$python" -m playwright install chromium
"$python" -m pytest -q
```

The disposable profiles intercept fixture pages and invoke the toolbar
handler. Test hosts substitute pipes for pw-record and fake all keys.
Synthetic PCM exercises recognition, wake controls and reconnect. Scripted
speech also crosses the native port. Adapter tests drive the real worker
and content scripts with a scripted controller boundary, counting calls and
using scripted Haiku tool calls. Vision tests substitute the tab grant and a solid synthetic frame and check the masked pixels. Run pytest with --durations=20 for local timing. During the owner trial record call counts, elapsed time and any unexpected effects without logging speech or page text. No live send,
desktop input, browser history or cloud service is needed.

## Local live evaluation

For changes affecting model behaviour, run this separate, paid check from
`iris1` on the candidate after the offline checks. Use the Python environment
with pytest, Playwright and Chromium described above.

```sh
IRIS_LIVE=1 "$python" -m pytest -qs evaluation/learning.py evaluation/scoped.py evaluation/compact.py evaluation/rapid.py --tb=no
IRIS_LIVE=1 "$python" -m pytest -qs evaluation/live.py --tb=no
```

The rapid check exercises visible and collapsed destinations with fake keys.
Direct requests use live Haiku throughout. Other cases inject a scripted
question or a malformed completion before handing the conversation to Haiku.
These checks skip under CI. Default discovery excludes them even when credentials and
`IRIS_LIVE` are present. The explicit command uses the checkout's extension,
the normal Messages transport and synthetic speech. Each case starts a new
headless Chromium profile with intercepted pages, a disposable store and
a fake keyboard. No listener or practice server is needed.

Read each output line as case name, tool sequence, API times in milliseconds
and total request milliseconds including simulated replies. Empty sequences
are expected for literal dictation, shortcut, local-only and sensitive input.
Service failures count as incomplete live validation. Re-run a case with
`-k catalogue` for example. Report variability and inspect the actual effect
before attributing a miss to the model. Answer checks look for key facts and
can miss paraphrases. The transport returns content only, so this check
cannot report billed cost.

The live cases cover questions, hidden controls, corrections, choices,
clarification, dictation, cancellation, edits, focus, keys, navigation and
scrolling. Timeout invokes the controller's expiry callback. Scripted tests
remain responsible for specific failure responses, unavailable credentials,
stale handles, lost receipts, queues, forced tool sequences, private contexts,
form consent and auto-send. Keep these deterministic. Never exercise real
submission, desktop keys, owner speech or an existing browser profile here.

### Live pane evaluation

From this directory, explicitly opt in to paid Haiku calls with

```sh
IRIS_LIVE=1 "$python" -m pytest -qs evaluation/live_panes.py
```

This command uses the checkout, disposable Chromium profiles, synthetic
speech transcripts, intercepted pages, fake keys and a generated red frame.
Haiku receives the synthetic requests, filtered observations and requested
masked image. The runner reports tool names, elapsed seconds and measured
effects. Default pytest discovery excludes this file. The runner also skips
without the opt-in, even with a configured key.
