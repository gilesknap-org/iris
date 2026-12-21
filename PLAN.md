# Iris

Iris Voice is a standalone Chrome extension. Click the toolbar icon to listen. Say “Iris stop” or “Iris off” for standby, then click or say “Hey Iris” to wake. Click while awake to release the microphone.

Focus a text field or editable composer and speak normally to dictate. Clear navigation phrases still run as commands. Prefix a browser request with “Iris” to bypass dictation or say “dictate” before text that sounds like a command. Say “set focus to” followed by a unique field label. Dictation follows ordinary typing and caret moves in the same focused editor while speech is being recognized. Switching fields or selecting new text stops insertion. With auto-send enabled (the default), verified dictation in a focused editor starts a two-second countdown, even if the editor already contains typed text. Enter can submit the entire message. Press Escape or say “wait” to keep the draft. Further speech pauses sending. Continue dictating to restart the countdown. Say “cancel” to remove unchanged dictation or “send it” to press Enter immediately. Say “cancel all” to request clearing the entire focused Chrome editor, including typed text. Click or say “Yes” or “No” within ten seconds. “Cancel” and “Back” also decline. While the prompt is open, other dictation and navigation requests are ignored. These commands must stand alone. Say “dictate cancel all” to insert those words literally. Clicking or typing stops the countdown. After a manual edit, the next dictation starts a new countdown and “cancel” removes only the new dictation. Losing focus invalidates the old draft. Enter can submit a form, send a message or insert a newline. Turn off automatic Enter in extension Options. An inferred single background editor only receives text. Say “Iris dictate here” in a focused field to remember its structure for this origin or “Iris clear dictation target” to forget it. An explicitly focused editor takes priority.

From a web page, say “open a new tab” or “open a new browser tab” to open one active tab in the focused window, even while editing text. You can repeat the command from the new tab. To visit a site, try “open a new tab and go to example dot org” or “open a new tab, go to example.com”. Iris accepts a single domain and uses HTTPS. For unclear names, paths or multiple destinations, Iris asks you to repeat the full request and leaves the tabs unchanged. If your text starts with a new-tab command, say “dictate” first, as in “dictate open a new tab and explain the steps”. Say “open” followed by a visible tab label for an in-page tab. “Next tab” and “previous tab” switch browser tabs.

## Choosing a visible destination

Say “Iris, list threads” or “Iris, list buttons.” Longer requests like “Iris, give me a list of threads I can switch to” also work. Iris numbers up to ten visible choices. Selecting a destination opens it. For an informational list such as “Iris, list book titles”, selecting a number shows the corresponding details without clicking anything. Asking for the list opens nothing. Say “two”, “the second one” or “the one about keyboard shortcuts” without repeating “Iris”. Use consecutive words from a displayed label or group heading. If several match, Iris repeats the list so you can choose by number. Say “Cancel” or click × to leave the dialogue. Changing tabs or navigating away also closes the list.

While the list is active, Iris treats speech as a reply, including draft commands and dictation. You have 20 seconds to start speaking. Once you start, the list stays open until Iris processes your reply. After timeout or dismissal, normal dictation and automatic Enter resume for new speech. Ask for a fresh list before answering again.

Only visible controls in the current page or active overlay are considered. The scan is limited to 80 controls. Iris skips destinations marked current or selected, external links, toggles and controls it cannot verify. Scroll first to reveal more choices. Iris matches visible region names and control types locally and can ask Haiku to identify other groups. Replies are matched locally. Numbering stays tied to the original controls even if live updates move them. Iris tries the original selected control even if other choices disappear. If that control disappears, is replaced, changes its label or destination, or becomes unavailable, ask for a fresh list. A page can change what a button does without a visible change, so check the result.

## Other commands

Say “Help” for the local guide, then “Panes” or “Controls”, “Back” and “Close help”. “Iris show links” displays Iris’s own two-letter hints for eligible controls for 15 seconds. Say “Click Delta Foxtrot” for DF or “Cancel”. External Vimium integration is unavailable.

Reload Iris Voice at chrome://extensions and restart listening. For keystrokes, install evdev with `uv pip install --python ~/.cache/iris/speech/bin/python evdev` and ensure the current user can write to `/dev/uinput`. The native speech host creates a Linux virtual keyboard. Iris verifies focus in Chrome before requesting a key. The desktop sends it to the window focused at delivery, so avoid switching windows during dispatch. The host rejects requests older than 250 ms. If delivery is uncertain, check the destination before trying again. “Enter” presses Enter directly. “Hit Enter” and “Press Enter” require an unchanged draft. Try “Tab”, “Control C”, “Shift Tab” or “Alt X”. Shortcuts can affect Chrome or the desktop. Sensitive shortcuts use the same Yes or No confirmation. Enable a confirmation tone in Options.

For a Linux desktop editor, stop the extension microphone and run `/usr/bin/python3 desktop.py` from this checkout. Add `--auto-enter` to enable the two-second timer. This separate local mode uses the existing speech environment and AT-SPI EditableText. It inserts a newline in multiline fields or requests the original widget’s Activate action. It cannot emulate arbitrary Enter shortcuts. It skips selected text and unsupported fields, including Chromium fields without EditableText. Use the extension for Chrome. Stop the helper with Ctrl+C.

For diagnosis, right-click the extension icon, choose Options and select Start logging. Logging stays on across reloads and restarts until stopped. The latest 200 entries stay in local extension storage, including recognized dictation, missed commands, decisions, responses and errors. Redaction can miss sensitive text. Clear history removes saved entries. Export JSON produces a separate copy. Review it before sharing.

## Current browser approach

The extension’s native helper calls the Anthropic Messages API directly using `CLAUDE_API_KEY` from `~/.env`. Contextual commands and `./check --haiku` incur API usage. Keep the key out of Chrome, diagnostics and Git.

Say “open” followed by a visible panel or tab name, even while editing. Iris prefers an exact eligible label over a related toggle. A matching heading alone cannot establish that a pane is open. Iris checks the control’s state and the pane it controls. A selected item can still be collapsed. Iris checks explicit expansion state and whether the controlled pane is rendered, even outside the viewport. Drawers hidden only by a zero width or a CSS transform can still appear open to Iris. If several controls match equally, say “the first one” or “the second one” in screen order.

Iris can reveal a collapsed pane when its control lists the destination and identifies the pane. It checks the updated pane once after 300 ms before selecting the destination. Hidden controls cannot establish that relationship. When Iris suggests a pane, explicitly say “open” followed by the pane name, then repeat the destination request to scan the visible controls again. For ordinary buttons in a labelled group of views, use the literal name. Say “open Files” for a button labelled Files. Adding “panel” can prevent a local match. Include a trailing letter in the spoken name unless the page marks it as a keyboard shortcut. If the page changes focus or takes longer to load, repeat the command when the pane is visible.

Iris rejects incomplete labels on buttons, tabs and pane controls. If a tab name is clipped, scroll it fully into view before trying again. Ordinary web links can still match their own visible text when a referenced title is hidden or offscreen. Hidden text can block unsafe actions and cannot supply a destination name. Some sortable tabs may still be blocked when their drag instructions use unfamiliar wording that sounds like an action. With logging enabled, blocked requests include a reason category in diagnostics.

Keep browser commands such as adjacent tabs and scrolling local. Use the same visible controls, headings, nearby text, group relationships and state on every HTTP or HTTPS page. Resolve simple exact matches locally. For contextual requests, ask Haiku for navigation, an answer or clarification. Recheck the document, visible rows, original controls and focus before acting. Avoid site-specific selectors, prompts and command vocabulary.

Chrome needs site access for the pages where Iris runs. After changing the extension, reload it from `chrome://extensions` and check its site access. Only the active top-level document is supported. Cross-origin frames, shadow roots and canvas contents are outside this prototype.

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

Run `./check` after changes to Iris Voice. Keep these three system checks small. They cover toolbar and voice modes, opening and switching tabs, and visible controls on a fictional sidebar and library catalog. The runner calls the toolbar handler, feeds synthetic speech to the local recognizer, and loads the extension in disposable Chromium. It substitutes a recording device for the virtual keyboard and relays its keys only to disposable Chromium. It leaves the real microphone, keyboard and browser session alone.

Run `./check --haiku` for three real requests with fictional data. Check that ambiguity produces a clarification without a click, that a unique status selects the right thread, and that the available book opens via the correct one of two identical buttons.

Use the existing Linux Iris speech environment and native host manifests, uv, and FFmpeg with Flite. If the Playwright browser is missing, run `uv run --no-project --with playwright==1.66.1 playwright install chromium --no-shell`.

No unit tests, CI, extra documentation or packaging. Report how to run the prototype and what failed in the thread.
