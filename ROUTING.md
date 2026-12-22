# Speech routing at RC7

[Issue #110](https://github.com/gilesknap-org/iris/issues/110) uses
[v0.6.0-rc.7](https://github.com/gilesknap-org/iris/tree/v0.6.0-rc.7)
as its rollback point. Manifest `0.6.0.7` at
`403da1cf518ab4be3fd6e3119cc89d863b704874` has the same tree as testing
`01746da55b22e2a663d04a0ff0745a9fe0d0307e`. On that tree,
`./check --haiku --offline` passed all three checks with simulated responses
and `./check --navigation` passed teaching and replay after restart. Both
use disposable Chromium profiles, synthetic input and fictional pages.

## Who decides today

1. [speech.py](speech.py) `route` normalizes speech and handles wake state.
   It emits a mic check, literal text after “dictate”, a draft control,
   a recognized command or an unmatched transcript. A tentative wake alias
   can carry a possible local control while preserving the original words.
2. [worker.js](chrome/worker.js) uses the session and editor captured at
   speech onset. Active confirmations, choices, teaching, hints, responses,
   help and draft controls can consume speech before ordinary dispatch.
   Chrome checks tentative aliases against local controls.
3. The worker computes dictation eligibility, then tries browser controls,
   shortcuts and focus commands first. An addressed `generalQuestion` sends
   only the transcript to Haiku unless a local guard intervenes. Even an
   unknown verb like “Iris fetch the blue folder” takes this path.
4. Eligible unaddressed speech uses the editor rules. Chrome checks the
   destination, inserts and verifies text, then manages the draft or reports
   failure. Remaining unmatched speech stops locally. For example, “Iris
   dictate my private notes” is excluded from general questions and reports
   “No matching Iris command”. Starting with “dictate” instead forces text.
5. `navigate` handles adjacent tabs locally. For short open, show or switch-to
   requests, [routes.js](chrome/routes.js) can look up a route by origin,
   application and command. [navigation.py](navigation.py) checks personal
   routes before the bundled pack. Chrome verifies replay. A stale prefix can
   lead to teaching. If no step matched and nothing was activated, Chrome
   can try local page resolution. Replay never falls through to Haiku.
6. [page.js](chrome/page.js) `pageCommand` resolves visible controls, lists
   and panes. It can reveal a pane and inspect it again. Without candidate
   rows, Chrome returns the local result or offers teaching when eligible.
   With rows, stale replay and local-only restrictions prevent model use.
   Otherwise Chrome sends candidates and, when enabled and eligible, an
   image. It rechecks the active tab, original document and page context
   before acting, answering or clarifying. A hidden destination or outage
   can lead to teaching. Only confirmed demonstrations are saved.

## Offline comparisons

Search [check](check) for the quoted fixtures or helper names.

| Decision | Evidence |
| --- | --- |
| Prompt owns the reply | `open a working thread` then an addressed greeting leaves the model count at one. `the first one` selects the original choice after reordering. |
| Local miss vs general handoff | `Iris dictate my private notes` and `Iris fetch the blue folder` distinguish zero calls from one question with no page scan, draft edit or click. |
| Literal text and privacy | `dictate Iris open the available book` inserts the command literally. The alias prose loop makes no page or native requests. `Sensitive request withheld` checks redaction and zero requests. |
| Page handoff | `open the thread waiting for me` and `open the available book` (with and without “Iris”) each add one model call and one activation on unrelated layouts. |
| Empty page | With no rows, `Iris click the available book` reports a miss and `Iris open the available book` invites teaching. Neither adds a model call. |
| Interrupted or unavailable | `pending_request` and `resume` cover tab, focus and document changes. The Offline layout gets one model call, recovery guidance, no activation and no saved route. |
| Teaching and replay | `demonstrate`, `saved` and the restart phase cover refusal, persistence and local replay. `uncertain` records panel, menu and Files once each (`PMF`), a verification error and zero model calls. |

## First migration boundary

Start with an explicitly addressed navigation request that Chrome can
report as unmatched **before any action**. Let Python choose the next step
from that observation. Keep live identity checks, execution, verification
and feedback in Chrome. Distinguish a clean miss from a block, interruption
or uncertain action, including a pane already opened. A generic error is
insufficient evidence to retry. Preserve prompt ownership, dictation,
question privacy and RC7 access to `~/.local/share/iris/navigation.db`.

## Phase 1 change from RC7

[haiku.py](haiku.py) `route_navigation` now decides whether an ordinary
navigation miss goes to the model, teaching or local feedback. The browser
reports a miss only after local resolution has exhausted its candidates.
It retains the document snapshot even for an empty set of rows. A blocked
control, an interruption, an uncertain pane change and a click are terminal
for fallback. Chrome stops these outcomes before the native routing call.
Python checks the outcome and attempt flag defensively. Successful local
commands need no new host call.

An explicitly addressed miss with no rows now gets one model call before
clarification or eligible teaching. Chrome supplies the filtered application
name when available. Empty misses are text-only even with screenshots
enabled. Chrome rechecks the active tab, document, URL, focus and pane
before acting on a delayed local teaching or stop decision. An unaddressed
empty miss gets a local Python decision without speech, application name
or image. Both catalog phrasings with
visible candidates still get one model call and one verified activation.
`./check --navigation` exercises the empty layouts through the native host
with simulated HTTP. `./check-visual` checks the refusal paths at that boundary.

The worker still owns prompt and draft precedence, tentative wake aliases,
dictation eligibility, browser and focus commands, general questions,
unmatched speech, route lookup and replay, list requests, and the choice
between teaching and feedback after a model reply or outage. Chrome retains
live privacy, identity and execution checks throughout.
