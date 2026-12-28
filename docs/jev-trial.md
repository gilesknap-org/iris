# Jev voice trial

This isolated comparison starts at Iris beta candidate `81ecaf4`. Only the
disposable native host opts in. Normal Iris and its installed listener keep
their existing routing. Use synthetic material exclusively. In this trial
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
Haiku handles follow-up observations after a click. The first decision
can be fast while the whole interaction still takes a second or longer.

Run the four recorded cases offline from the trial worktree with models set up.

```sh
uv run pytest --jev -k 'focused_navigation or dismissal_prose or explicit_click_with_duplicate_labels'
```

Paid runs require explicit local `--live --jev` or `--record --jev` and
`IRIS_TRIAL_KEY_FILE` pointing to a private temporary OpenRouter credential
file outside the checkout. The ordinary paid run omits `--jev`. No cloud
credentials are required for replay. Jev recordings live in a separate
fixture. The full ordinary suite is not recorded in Jev mode.
