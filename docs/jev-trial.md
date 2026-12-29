# Jev voice trial

This isolated comparison starts at Iris beta candidate `81ecaf4`. The disposable
test host and an explicitly enabled owner trial launcher can opt in.
Normal Iris keeps its existing routing. Use synthetic material for tests. In this trial
ordinary focused speech, current page context and recent history may go to
OpenRouter and TypeSafe, including words previously handled entirely locally.

After explicit shortcuts, exact saved commands and exact unique control
matches, the trial skips fuzzy matching and command-starter classification
for ordinary eligible requests. It passes the current filtered observation
and history to Jev 1.16. Each clickable row supplies one possible action.
Other choices include handoff, dictation when allowed and completion when
the original tool set permits it. Jev cannot choose arbitrary coordinates.
More than 255 total choices, low confidence (below 0.80), an unavailable
decision or a handoff leave the decision to Haiku. The threshold is
exploratory. There is no claim that the scores are calibrated.

The original session checks page eligibility again before Haiku. The
existing receipt, permission, Stop and duplicate-action paths still apply.
After a Jev click, the next request includes the updated DOM, the original
request, recent history and the sequence of click receipts. Jev answers three
questions in parallel. Did the last action work? Is the goal complete?
Which step should come next? A dispatched click alone does not prove success.
All three answers must meet the confidence threshold and agree. Jev can
then finish or choose a new clickable target. It cannot change a partially
executed request into dictation. Uncertain effects, unsupported actions
and inconsistent answers pass the entire remaining turn to Haiku. The
existing tool budget still applies. No screenshot goes to Jev.
Keep direct handoff as the baseline. If failed tasks reveal missing visual
information, compare a Jev image retry with immediate Haiku handoff on
the same synthetic cases, measuring success, latency and screen exposure.

## Local command experiment

Exact shortcuts, Dictate and learned commands still run first. On a new
turn Jev can also propose Cancel, clear field, Stop, standby, Help, recover
draft, focus main, Back, Forward, previous or next tab, scrolling and
keyboard shortcuts. The existing checks still apply. Enter chosen by Jev
is a proposed key press requiring review. Jev cannot approve an action.

Jev sees whether the last insertion is still removable, whether a keyboard
is available, and the current scroll mode, selected pane, direction and
distance. When needed, a second decision chooses the scroll parameters
or a base key and modifiers. Only relative moves need a confident distance.
For the top, bottom or pane selection, Iris still checks the direction and
pane. A scroll receipt at a limit tells Haiku which way the pane cannot
move, so it can explain the limit or continue elsewhere. If it immediately
tries the same edge of the same pane again, Iris reports the limit locally
without scrolling again. Uncertain decisions
pass to Haiku. The keyboard in the command scenarios is simulated and
never sends desktop keys.

For a single-axis scroll, Iris treats the omitted distance as zero. It
still requires at least one distance and validates both before dispatch.
If the model finishes silently without acting, Iris shows what it heard
privately with the last known scroll limit or a neutral “No action confirmed.”
Explicit failures keep the model’s explanation.

Only exact Stop and Cancel reliably interrupt an ongoing action immediately.
A paraphrase can wait in the voice queue. A cancellation spoken during a
task must not remove a previous dictation after that task ends. Iris blocks
model-proposed undo and redo shortcuts for speech that began during another
task, including after a handoff to Haiku. Direct “Undo” and “Redo” still work.

With models set up, `uv run pytest` includes Jev command replay in the
ordinary offline suite and CI. To isolate those commands or replay the
additional comparisons with Jev enabled, use these commands.

```sh
uv run pytest --jev tests/jev_commands.py
uv run pytest --jev -k 'focused_navigation or slow_answer or dismissal_prose or explicit_click_with_duplicate_labels or goal_directed or open_both_reports or page_divider'
```

Paid runs require explicit local `--live --jev` or `--record --jev` and
`IRIS_TRIAL_KEY_FILE` pointing to a private temporary OpenRouter credential
file outside the checkout. The ordinary paid run omits `--jev`. No cloud
credentials are required for replay. Jev recordings live in a separate
fixture. The full ordinary suite is not recorded in Jev mode.
