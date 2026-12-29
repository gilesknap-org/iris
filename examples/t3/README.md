# T3 Code voice commands

[commands.json](commands.json) shows 16 commands learned in T3 Code with
the current English control labels. Use it as a reference when teaching
Iris. Iris has no supported import for this JSON file.

## Try one in chat

Use a disposable workspace with synthetic content. Teaching uses Haiku
and recent voice history. Keep secrets out of the page and speech.

1. From chat, say “Iris, click Settings”, then “Iris, click Keybindings”.
2. Once Keybindings opens, say “Iris, remember those steps as show keyboard shortcuts”.
3. Check the name in “Learned commands”. Close Help and return to chat.
4. Say “Iris, show keyboard shortcuts” and check that Keybindings opens.

See [Teach a command](../../iris1/README.md#teach-a-command) for more
on recording steps and using variables. Replace a placeholder like
`{page}` with a visible page name when speaking. The file and issue
examples use an older format with a spoken `sample` and a `variable`
inside the target label.

## What to expect

Many examples start with **Toggle right panel**. Start with the panel
closed and check the workspace context in the steps. If the labels or
layout differ, teach the sequence you see. “Stop” cancels remaining
steps but leaves completed clicks in place.

- “Open a new browser”, “open a new terminal” and “show keyboard shortcuts”
  worked in testing. **Browser B** and **Terminal T** each open a new
  tab every time, even if one is already open.
- “Show {page} settings” was verified only from chat. When Settings was
  already open, Haiku finished the command.
- “Show sub agents” required Haiku.
- The label “Issue #150: Example issue” was edited for illustration.
  The edited step was not replayed.
