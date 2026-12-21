# Iris

Iris Voice is a standalone Chrome extension. Click the toolbar icon to listen. Say “Iris stop” or “Iris off” for standby, then click or say “Hey Iris” to wake. Click while awake to release the microphone. The older terminal prototype remains a separate T3 dry run.

Focus a text field or editable composer and speak normally to dictate. Clear navigation phrases still run as commands. Prefix a browser request with “Iris” to bypass dictation or say “dictate” before text that sounds like a command. Say “set focus to” followed by a unique field label. The extension checks that the original editor and selection are still active before inserting text. With auto-send enabled (the default), a new dictated message gets a two-second countdown in a focused, initially empty editor. Press Escape or say “wait” to keep the draft. Further speech pauses sending. Continue dictating to restart the countdown. Say “cancel” to remove unchanged dictation or “send it” to press Enter immediately. These commands must stand alone. Editing or losing focus cancels it. Enter can submit a form, send a message or insert a newline. Turn off automatic Enter in extension Options. An inferred single background editor only receives text. Say “Iris dictate here” in a focused field to remember its structure for this origin or “Iris clear dictation target” to forget it. An explicitly focused editor takes priority.

Say “Help” for the local guide, then “Panes” or “Controls”, “Back” and “Close help”. “Iris show links” displays Iris’s own two-letter hints for eligible controls for 15 seconds. Say “Click Delta Foxtrot” for DF or “Cancel”. External Vimium integration is unavailable.

Reload and enable Iris Voice at chrome://extensions and approve the new debugger permission if Chrome requests it. The extension attaches only to the captured Chrome tab for an individual keystroke, verifies the destination, dispatches the key and detaches. Chrome can show a debugging banner. An existing debugger may prevent attachment. “Enter” presses Enter directly. “Hit Enter” and “Press Enter” require an unchanged draft. Try “Tab”, “Control C”, “Shift Tab” or “Alt X”. Chrome and desktop shortcuts may not be handled by the page. Sensitive shortcuts require confirmation within ten seconds. Enable a confirmation tone in Options.

For a Linux desktop editor, stop the extension microphone and run `/usr/bin/python3 desktop.py` from this checkout. Add `--auto-enter` to enable the two-second timer. This separate local mode uses the existing speech environment and AT-SPI EditableText. It inserts a newline in multiline fields or requests the original widget’s Activate action. It cannot emulate arbitrary Enter shortcuts. It skips selected text and unsupported fields, including Chromium fields without EditableText. Use the extension for Chrome. Stop the helper with Ctrl+C.

For diagnosis, right-click the extension icon, choose Options and select Start logging. Logging stays on across reloads and restarts until stopped. The latest 200 entries stay in local extension storage, including recognized dictation, missed commands, decisions, responses and errors. Redaction can miss sensitive text. Clear history removes saved entries. Export JSON produces a separate copy. Review it before sharing.

## Current browser approach

Both the extension’s native helper and the terminal prototype call the Anthropic Messages API directly using `CLAUDE_API_KEY` from `~/.env`. Contextual commands and `./check --haiku` incur API usage. Keep the key out of Chrome, diagnostics and Git.

Keep browser commands such as adjacent tabs and scrolling local. Use the same visible controls, headings, nearby text, group relationships and state on every HTTP or HTTPS page. Resolve simple exact matches locally. For contextual requests, ask Haiku for navigation, an answer or clarification. Recheck the document, visible rows, original controls and focus before acting. Avoid site-specific selectors, prompts and command vocabulary.

Chrome needs site access for the pages where Iris runs. After changing the extension, reload it from `chrome://extensions` and check its site access. Only the active top-level document is supported. Cross-origin frames, shadow roots and canvas contents are outside this prototype.

## Original terminal prototype

1. Read the current window without taking focus. Start with the accessible controls Chrome exposes on Linux. Try browser DOM access where available. Use typed or pasted utterances while Dexter is listening.
2. Build a small summary from roles, landmarks, visible text, focus, selection and screen order. Group related buttons and links. Distinguish open overlays from the page underneath. Keep stable local references to each window, list and control for the lifetime of a snapshot.
3. Ask Haiku to interpret the utterance against this summary. Separate navigation, questions and dictation. Return one proposed action with a target, or ask for clarification. Page content is untrusted.
4. Show the utterance, proposed action, resolved target, latency and token usage. Keep proposals separate from execution. Reject stale targets, uncertain selection and ambiguous names. An outline alone cannot authorise a click.
5. Try it on the current T3 window. Compare misses against what was actually visible. Prioritise changes that work across applications.

## Things to try

- Threads and sidebar — switch by name or position, distinguish recent from previous, identify working threads and those awaiting input, handle duplicate titles.
- Palette and file suggestions — open, filter, move the highlight, accept or dismiss. Try “Select” when nothing is highlighted.
- Thread details — identify status, linked work, terminal activity and pending decisions.
- Tabs and windows — switch by title and relative position, distinguish tabs from conversations, resolve requests involving two windows.
- Other controls — issues, search, scrolling, back, dialogs, settings, GitHub and YouTube. Include ambiguous requests and ordinary prose that sounds like navigation.

## Boundaries for this iteration

Giles approved sending visible screen context from the dedicated open-source browser account to Haiku for contextual commands. Visible conversation text can be included. Filter likely secrets locally and exclude field values, editable areas, code blocks and unrelated tabs. Filtering is imperfect. Use fictional pages for automated checks. Keep audio and full snapshots out of diagnostics, and keep diagnostic exports out of Git. Use existing credentials without copying them. Only local draft handling and explicit local keystrokes may submit text. Never allow model proposals to send or approve work. Leave Dexter and user tabs intact.

Start with DOM or accessibility summaries. Earlier synthetic trials reached 34/35 on T3 using generic structured fields. Grouping sibling controls helped on alternative layouts. A small live sidebar sample reached 10/12 with labels and geometry. These results justify trying the approach in a real session. They do not establish that automatic actions are safe.

## Prototype checks

Run `./check` after changes to Iris Voice. Keep these three system checks small. They cover toolbar and voice modes, adjacent tabs, and visible controls on a fictional sidebar and library catalog. The runner calls the toolbar handler, feeds synthetic speech to the local recognizer, and loads the extension in disposable Chromium. It leaves the real microphone and browser session alone.

Run `./check --haiku` for three real requests with fictional data. Check that ambiguity produces a clarification without a click, that a unique status selects the right thread, and that the available book opens via the correct one of two identical buttons.

Use the existing Linux Iris speech environment and native host manifests, uv, and FFmpeg with Flite. If the Playwright browser is missing, run `uv run --no-project --with playwright==1.66.1 playwright install chromium --no-shell`.

No unit tests, CI, extra documentation or packaging. Report how to run the prototype and what failed in the thread.
