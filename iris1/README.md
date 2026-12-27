# Iris 2.0.0 Beta 1

Chrome shows this trial as version 2.0.0.9.

If you speak for about two seconds without a text box focused, Iris shows
“No text box focused”. You can keep talking. When Iris recognises dictation
without a focused editor, it keeps the words locally. Focus the intended
editor and say “Recover draft”.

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

Say “Rename one to show season” or “Correct one to show season”.
Give just the new words before any [value] or [number]. Check the preview
and say “Save”. To remove a command, say “Forget one”, check the phrase
and say “Forget”. Say “Cancel” to drop the pending edit and keep the list
open. Say “Cancel” again to close Help. Changes apply
only to this site. If the name is taken, both commands stay as they were.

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

## Remember recent steps

After navigating by voice, say “Remember that”. Check the name Iris shows.
Say “Okay” to keep it, “Rename to morning routine” to change it, or
“Delete” to remove it. “Rename” alone lets you give the new name next.
Stop or silence leaves a saved command in place. Check learned commands
in Help if the result is unclear.

Voice requests to rename or forget take effect without a second approval.
Renaming cannot overwrite a different command. Replacing a command requires
“Yes” and discards the previous definition. Deleting the replacement
does not restore the old one.

This Linux beta recognizes speech locally. Unresolved commands can send
speech and visible page context to Anthropic. Use disposable pages and
synthetic text. The live listener can insert text, activate controls and
issue real desktop keys.

The toolbar shows ZZ for standby, ON for listening, … for processing,
? for a question and ↵ during the two-second send delay. Say “Wait” to
keep the draft. Say “Help” for an overview, “Help drafts” or another
topic title for details. While Help is open, speech only controls Help.
Back returns to the overview or dismisses it from there. Stop closes Help.
Cancel also closes Help unless you are editing a learned command. When
Help closes, Iris returns focus to the original control on the same page
if focus was lost. You can dictate immediately.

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
- A command without “Iris” in front can be taken as dictation while a text
  box has focus.
- With no text box focused, background speech can reach Haiku and could
  occasionally cause a click. Say “Iris off” while talking to someone else.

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

**Debug mode** in Iris Options is off by default. The checkbox takes effect
immediately and persists across restarts. On this machine, hourly files in
`~/.local/share/iris1-beta/debug/` record recognised requests, routing,
browser operations, Haiku request bodies and tool replies, timings, and
the host and running worker builds. The worker reports its own embedded
version. Bump it alongside the manifest when changing the build.
Private or excluded captures omit speech. Some control events record
only the route. Logs can contain dictation, earlier conversation history,
drafts and page content. Avoid sensitive material. Iris does not log audio,
image blocks or HTTP headers.

The host removes expired files at startup and before writes (seven days
since the last write, 100 MB total). With Iris connected, **Stop and delete
debug logs** switches off logging and removes these files. This does not
delete learned commands or the separate summary below.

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
elsewhere on the page. Risky keys still require approval. Iris asks before replacing
a selection or typing into a nonempty field with an unreadable selection.
Ordinary typing may trigger live search or autosave on the page. Dictation keeps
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
Haiku can correct rejected proposals within the tool limit.
Temporary search focus returns to the original visible editor on the same
page if the search field still has focus when the turn ends. Natural replies and tool receipts can
follow. Audio and local approval decisions stay local. Other replies can reach Haiku.
Incognito, disabled origins and protected focus block cloud requests.
Filtering cannot identify all private material. Disable cloud access on
private sites. With no text box focused, ordinary speech goes to Haiku as a
request instead of being typed. If nothing on the page fits, Iris types
nothing and shows a short failure, or finishes quietly after chatter.
With an editor focused, ordinary prose is typed locally. An unresolved command
word such as “Switch” or “Show” still goes to Haiku. Use “Dictate …” to type
those words literally. If insertion fails, Haiku can receive the words and the
failure unless privacy settings or sensitive content prevent it. Short
unrecognised phrases during scrolling and lone fillers stay local. Haiku can
inspect a failed action and explain what happened. After an uncertain click,
Iris blocks a repeat on that target. After uncertain typing, key delivery or
sending, Iris blocks further actions for that request.

The adapter offers click, focus, set_state, scroll, type, known
navigation commands and keys when available. An observation replaces old
handles. Iris suppresses repeat clicks on the same role and name within
that request. When a click detaches the page, Iris ends the request quietly.
Check the page before repeating a consequential action.
After five seconds a small progress message shows the step and reminds you
to say Stop. Iris asks whether to continue after 15 calls by default. You
can change this in Options. Each wait lasts at most 30 seconds.
Haiku uses ask to request speech. Final answers close the dialogue immediately.
Only answer when Iris says it is waiting. Leave auto-send off during trials.
Stop invalidates pending work and queued speech. A new “Iris, …” command
or explicit dictation takes priority. Other speech waits in order with
its original target. Answers belong to the question active at speech onset.
Extra speech during reply processing stays local as a held draft.
Use “Recover draft” to retrieve held words before disconnecting. Completed
effects and data already sent to the service cannot be recalled.

## Panes and optional vision

For an initial “Scroll down”, “Scroll to top” or “Scroll to the bottom”,
Iris starts at the focused element and works outwards until it finds a
scrollable region or a group containing one. It picks the largest visible
scrolling area there. With nothing focused it uses the largest on the page,
falling back to the document. Named and remembered panes take priority. Try
“Scroll the right pane up”, “Scroll the sidebar to the bottom” or
“Scroll Notices down”. Iris uses headings, accessible names, landmarks and
the horizontal third containing the pane’s centre. For a position with
several candidates, Iris picks the largest visible area. Missing or
ambiguous names give a retry hint. A limit stops that pane. Focus and selection
stay put. A question or review takes priority over page scrolling.
A completed answer takes an unqualified scroll only if the answer overflows.
Try “Scroll Notices pane down” or “Scroll the main conversation down”.
An exact name takes precedence over a generic description.

While ↕ is on the toolbar, Iris keeps scrolling the same element even
when other panes appear. If it disappears, the next scroll ends the mode
instead of moving another pane. “Scroll right pane”
selects it without moving. Say “Left pane”, “Middle pane” or “Right pane”
to switch. “Up”, “Down”, “Page up” and “Page down” move 80% of a pane.
Add “a bit”, “a little” or “a little bit” to “Up” or “Down” for 20%, or
“a lot” for three normal steps. The size can come first or last, including
in full commands like “Scroll a little bit up” or “Scroll down a lot”.
While ↕ is showing you can also say “Go down” or “Go up a little”.
“More” and “Again” repeat the last move.
“Top” and “Bottom” jump to an end. Leaving the page ends scroll mode.
“Done” ends it and runs “Focus main” to return to the main editor.
Iris ignores unrecognised phrases of up to three words and keeps the
last pane and movement, even without editor focus. For a short reply,
say “Dictate” before the text or say “Done” first. Other commands and
longer speech leave the mode and run normally. A lone filler is
ignored unless it matches a whole phrase in the SQLite `scroll` alias scope.

For “Resize the right pane”, Haiku can request CSS width or height changes.
Iris measures the result and restores an ineffective inline override.
A page with an accessible separator may also accept a synthetic pointer
drag. Iris reports the separator and adjacent elements’ bounds. A move
delivers a pointer event to the specified element. Synthetic events cannot
move the desktop pointer or reproduce native hover. Pages that require
trusted input or use custom drag handles may need manual adjustment.
Iris does not learn resize preferences in this build.

**Allow unmasked screenshots for Haiku** in the toolbar context menu starts
off and persists across restarts. When enabled, Haiku can request an image
of the entire visible page, including drafts, visible passwords and QR codes.
Text filters cannot protect pixels. Turn this off before viewing private
material or keep the site local only.

Clicking the toolbar icon on the page grants temporary activeTab access.
Without that grant, or if capture fails, Haiku can continue using the DOM.
A counted notice appears when sharing. Large PNGs are downscaled to fit the
native connection. Iris sends the image on the next call only and keeps it
out of logs and conversation history.

## Try the controls

1. Click the toolbar icon and wait for ON. Say “Help”, then “Stop” or click
   Stop. “Iris off” and “Iris stop” enter standby. Click or say “Iris”,
   “Hey Iris” or “Iris on” to wake. “Iris help” works directly from standby.
2. Say “Next tab”, “Previous tab”, “Click Settings”, “Focus Search”,
   “Select Details” or “Toggle Filters”. Named commands try compatible
   visible controls by exact name, whole words, then a clear fuzzy match.
   Ambiguous targets can produce numbered choices through Haiku.
3. “Hide side chat” and “Close side chat” work locally with a named pane and
   a linked disclosure control or native details element. Without a unique
   match, Iris asks Haiku when permitted, even if a previous request
   removed the pane. “Toggle side chat” can
   reopen it. “Focus main”, “Focus main chat”, “Focus main editor”, “Main pane”,
   “Return to main chat” and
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
   focus it or “Cancel” to leave focus alone. Header and search fields are
   excluded from main focus. When a close or hide leaves no editor focused,
   Iris returns to the most recently focused visible text box, including
   search fields. If main focus is unresolved,
   click or focus the intended editor before dictating or sending. Use
   “Recover draft” for speech held back during that ambiguity. A page that
   recreates its editors must preserve its own drafts.
4. Returning to a rich-text editor restores only the caret at the active
   end of the previous selection. If the draft changed or the position is
   gone, Iris places the caret at the end. While you stay in the editor,
   dictation replaces the live selection.
   Dictate ordinary prose at the caret of a focused text box. Say “Dictate next tab” for literal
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
   afterwards, “Cancel” removes the latest uninterrupted run of text Iris
   added, leaving surrounding text alone. This includes dictation and text
   inserted next to it or within it by Iris keystrokes, such as an accepted
   suggestion. A key can also start a new run. Iris may miss suggestions
   that arrive after 250 ms or mistake simultaneous typing for part of the
   key’s insertion. Moving focus, editing by hand, sending, Undo or Redo
   ends the run. Cancel leaves text restored by Undo or Redo alone.
   “Cancel all” asks before clearing the focused
   field, including typed text and search queries. Check the highlight
   and say “Yes” to clear. During a local approval, cancellation
   dismisses the question and leaves the field alone.
7. For a form action, Haiku approval request, selection replacement or risky key, review
   the local preview. Say “Yes” to approve or “Cancel” to
   decline. Other replies go to Haiku without approving the action.
   When Haiku asks a question, it receives the whole answer, including
   “Cancel”. Say “Stop” to end the task locally. Completed effects remain.
8. Click the icon while awake to disconnect. A lost connection shows !.
   Click again for a clean session.

## State and boundaries

Python owns the ordered matcher, local questions and serial requests. The
worker uses one Native Messaging port. At speech onset it binds the active
tab, document and focus. Each step checks its request and target. Editor
values used to validate actions stay in the document. The last check and
delivery of a Linux key cannot be atomic. A missing acknowledgement never
triggers an automatic retry.

Settings, aliases, learned phrases, templates and semantic steps persist
in iris.sqlite3. At listener startup Iris loads global aliases (scope `*`)
as whole spoken phrases. “Counsel” and “council” default to “cancel”.
Case and punctuation are normalized after separating an optional wake word.
“Seek legal counsel” stays prose, and “Dictate counsel” inserts the word
as recognized. Haiku receives the original transcript.

To add a global correction, use spoken wording on both sides and restart
the listener. An empty replacement ignores the whole phrase, including
during Help and questions. The defaults ignore “mm”, “err” and “er” only
on their own, preserving phrases like “5 mm”. Empty aliases with scope
`filler` also drop whole words from ordinary dictation. These default to
“uh”, “um”, “umm”, “mmm” and “hmm”. “Ah” and “yeah” stay ordinary speech
unless configured. A nonempty global mapping takes precedence. “Dictate …”
keeps the literal words. Speech onset still interrupts auto-send. Site aliases
still map a phrase to an action ID at one origin.

```sql
INSERT INTO aliases(scope, phrase, command)
VALUES ('*', 'show instructions', 'help'),
       ('https://one.test', 'tab forward', 'next_tab');
```

## Checks without a microphone

See the [development guide](../CONTRIBUTING.md) for setup, offline replay
and optional paid Haiku runs. Run the suite from the repository root.
