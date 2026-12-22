# Speech routing

[Speech recognition](speech.py) keeps wake, standby, microphone checks,
literal dictation and tentative wake aliases local. [Dispatch](routing.py)
offers ordered actions to [Chrome](chrome/worker.js). The active prompt
and speech-onset editor decide which action owns the turn.

1. Handle prompts, cancellations, confirmations and draft controls first.
   Explicit dictation cannot approve anything. Ordinary prose in an editor
   stays local. The existing bare command boundary includes “next” followed
   by one word. “Next tab” has a direct implementation.
2. Try known operations, shortcut chords, saved wording, scoped routes and
   visible controls locally. Try exact focus labels before asking for help.
   Failure to identify a unique field leaves the request unresolved. Failure
   to focus an identified field ends the request.
3. On an untouched miss, send the original transcript to [Haiku](haiku.py).
   Eligible addressed requests can include available command names. An
   explicit local navigation or list request can include filtered rows.
   Other requests start without page data. Haiku can ask for the page in
   a second call, even if no word in the request matches a visible label.
   A coincidental label alone never triggers page sharing.
4. Validate the reply and execute at most once. Report blocked, failed or
   uncertain execution locally. Never ask the model to retry an activation.

## What a reply does

* An answer opens the response panel. A question with no usable list shows
  the actual question and a listening indicator. Reply naturally within
  20 seconds or say Cancel or Back. No wake word or introductory phrase is
  needed. The worker keeps the original transcript and question and answer
  pairs through any handoff to teaching. Haiku can ask another question. Silence and
  fillers leave the original deadline alone. Explicit dictation and sensitive
  replies are withheld. A changed view or expired prompt stops the exchange.
* Numbered choices bind to displayed controls. Chrome rechecks each original
  identity before display and selection. A list request cannot directly click
  a model-selected item.
* A page action specifies a row and operation. Open leaves an open control
  alone, off closes an open disclosure, and toggle reverses a known state.
  The [page executor](chrome/page.js) checks live eligibility, identity,
  active document, focus and state. A focus choice references a safe editor
  by ID. Field contents stay in the document. Screenshots still require the
  existing opt-in, permission, masking and document checks.
* A dictation decision inserts the original transcript through the captured
  editor with automatic Enter disabled. The model supplies no replacement
  text. A follow-up cannot authorize a send or a save.
* A stable command selection can teach wording after verified execution.
  A clarified choice, page action or point cannot create a shared alias.
  A teaching request starts the separate demonstration flow below.
* Invalid replies and service failures are errors. Neither starts a
  conversation or falls through to teaching.

## Offline checks

Run `python3 -B -m unittest`, `./check --haiku --offline`,
`./check --clarification`, `./check --navigation`, `./check --correction`,
`./check-conversation` and `./check-visual`. Browser fixtures use disposable
profiles, synthetic speech and fictional pages. The clarification fixture
uses scripted replies, including an editor with and without a menu, a
catalogue, and a project list. It makes no claim about live model choices.

## Historical RC7 baseline and rollback

[Issue #110](https://github.com/gilesknap-org/iris/issues/110) uses
[v0.6.0-rc.7](https://github.com/gilesknap-org/iris/tree/v0.6.0-rc.7)
as its rollback point. Manifest `0.6.0.7` at
`403da1cf518ab4be3fd6e3119cc89d863b704874` has the same tree as testing
`01746da55b22e2a663d04a0ff0745a9fe0d0307e`. On that tree,
`./check --haiku --offline` passed all three checks with simulated responses
and `./check --navigation` passed teaching and replay after restart. Both
use disposable Chromium profiles, synthetic input and fictional pages.

## Who decided at RC7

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
   before acting, answering or clarifying. A hidden destination can lead
   to teaching. An outage offers retry. Only confirmed demonstrations are saved.

## RC7 fixture references

Search [check](check) for the quoted fixtures or helper names.

| Decision | Evidence |
| --- | --- |
| Prompt owns the reply | `open a working thread` then an addressed greeting leaves the model count at one. `the first one` selects the original choice after reordering. |
| Local miss vs general handoff | `Iris dictate my private notes` and `Iris fetch the blue folder` distinguish zero calls from one question with no page scan, draft edit or click. |
| Literal text and privacy | `dictate Iris open the available book` inserts the command literally. The alias prose loop makes no page or native requests. `Sensitive request withheld` checks redaction and zero requests. |
| Page handoff | `open the thread waiting for me` and `open the available book` (with and without “Iris”) each add one model call and one activation on unrelated layouts. |
| Empty page at RC7 (historical) | With no rows, `Iris click the available book` reports a miss and `Iris open the available book` invites teaching. Neither adds a model call. |
| Interrupted or unavailable | `pending_request` and `resume` cover tab, focus and document changes. The Offline layout gets one model call, recovery guidance, no activation and no saved route. |
| Teaching and replay | `demonstrate`, `saved` and the restart phase cover refusal, persistence and local replay. `uncertain` records panel, menu and Files once each (`PMF`), a verification error and zero model calls. |

## Original migration boundary at RC7

Start with an explicitly addressed navigation request that Chrome can
report as unmatched **before any action**. Let Python choose the next step
from that observation. Keep live identity checks, execution, verification
and feedback in Chrome. Distinguish a clean miss from a block, interruption
or uncertain action, including a pane already opened. A generic error is
insufficient evidence to retry. Preserve prompt ownership, dictation,
question privacy and RC7 access to `~/.local/share/iris/navigation.db`.

## Conversational teaching

Chrome starts [one session](chrome/conversation.js) on a teaching reply,
correction, missing step or stale route. The worker binds speech to that document at onset, bypassing dictation
and ordinary command routing. Trusted clicks and keyboard activations use
the local route scanner. Each turn supersedes pending suggestions and image
consent. [teaching.py](teaching.py) restricts Haiku to a question, a suggested
control index, a refresh, a visual request, revision or review. A question
during review keeps the observed steps. Revision drops the rejected
destination so the user can demonstrate a replacement. Only a
fresh explicit Yes on a locally summarized route permits a database write.
Service failure offers retry without opening a separate teaching dialogue.

Teaching images use independent opt-in and the navigation capture masks.
For On demand, the local Share once button authorizes one request. The worker
checks the document, turn, preference and Chrome permission around capture.
A missing image leaves the textual turn usable.

## Active replies

[interaction.py](interaction.py) classifies confirmation replies,
choice and hint cancellation, and draft controls on the speech event. Only
a complete “yes” counts as consent. Chrome checks that the same prompt
still owns the reply and enforces its deadline. A host missing this field
cannot resume a pending send or answer a confirmation. Restart the microphone
to load the updated host.

## Shared wording and confirmed demonstrations

After shortcuts, explicitly addressed speech can try an exact local alias
before its ordinary page or question path. For example, “Iris display files”
can replay “open files” and “Iris tab forward” can run “next tab”. Without
the wake word the existing editor and command rules still apply. Direct
built-ins and unrelated speech need no extra host request.
Learned wording requires a focused, inspectable web page with a supported
application name (up to 32 ASCII letters, digits, spaces or hyphens). On
blank or restricted tabs use the direct commands “next tab” or “previous tab”.

A wake command from standby has no speech-onset capture. For known wording,
Chrome uses the focused active web tab and pins replay to the document observed
at lookup. This leaves `target.id` absent, so actions requiring an onset
capture can skip new proposals. A missed onset while already listening does
not get a replacement target. From standby, a blank or restricted tab or
an unfocused window stops navigation with “Focus a web page first”.
Questions can still use the transcript alone. No command lookup or replay
is available without a web page.
Before replay Chrome rechecks the active tab in both listening modes.

A demonstration still needs a separate “Yes” after review. Saving it makes
its command available on this origin and application. Iris does not ask for
alternative phrases. The navigation host checks existing aliases in
`~/.local/share/iris/vocabulary.db` and resolves the current implementation
before replay. Conflicts stop locally. If a learned phrase has no route
on this site, ordinary visible controls, page assistance and teaching
remain available. Iris does not automatically rebind that phrase.

For unfamiliar addressed navigation, Chrome first tries visible controls.
For example, “Iris view forecast” can open a visible Forecast tab locally.
“Take me to” uses the “go to” matcher for this attempt. Only an explicit
miss before any action can offer commands in the normal page request.
A blocked target, choice prompt or attempted disclosure ends this search.

A confirmed demonstration saves only the original command and observed
route. A command mapped to a differently named destination is exact-only.
If “open files” is repaired to open Documents, “display files” keeps its
original Files meaning. It can use another matching local Files route.
Without one, ordinary navigation continues. If you then explicitly teach
“display files” on this site, the confirmed local route takes precedence
for that exact phrase. Correcting it leaves the shared alias intact.
Other sites keep their own routes.
The restart fixture learns “display files”, “display forecast”, “view forecast”
and both tab and scroll directions on first successful use.

An initial scan can report an untouched miss even when the local grammar
does not recognize the verb. “Could you open files”, “go forward one tab”
and “jump down a page” can then select an available command. A scan after
a disclosure or during a dialogue cannot grant that permission.

If focus cannot be verified, as in a focused iframe, ordinary questions
and page requests can proceed without command names. Iris checks focus
again before executing a selected command. A protected editor can still
allow browser commands while blocking dictation and correction records.

Haiku may choose a command ID only when the operation preserves the
meaning across uses. For example, “tab forward” can mean “next tab”
regardless of the current tab. “Switch to the currently snoozed thread”
can select different visible controls each time. That reply goes through
the usual page checks and creates no alias. Neither coordinates nor page
labels from the reply can become vocabulary. An unresolved request can
lead to clarification or an invitation to demonstrate a destination.

Chrome checks focus before asking and before running a selected command.
The native host resolves the command under normal conflict rules. Chrome
checks arrival for demonstrations, the selected tab and window for tab
switches, and actual movement in the requested direction for scrolling.
After success the host rechecks a fingerprint of the scope, phrase and
implementation, then saves the recognized phrase automatically. A failed
write never retries the action. There is no second model call to check
the wording and no confirmation for this alias.

Run `python3 -B -m unittest` and `./check --navigation` for direction,
scope, changing status, conflict, restart and call counts on disposable data.

## Correcting a navigation command

Say “Iris, that was wrong” as the next turn, within 30 seconds. The local
interaction handler can identify a replayed paraphrase, a newly verified
wording or a navigation request that Haiku interpreted as an action.
Iris can also correct a previously confirmed replacement, even if the
control is gone or a step had no effect. A successful action can still
be wrong. Iris never undoes or repeats it on correction.

For an unlearned Haiku action, Iris describes the interpretation in
general terms so it need not keep the chosen label or screenshot.
Selections from numbered lists and answers to clarification questions
do not create correction records. With focus on a blocked input such as
a password field, Iris still looks up an exact saved correction for an
eligible command but keeps no new correction record.

The worker keeps one temporary record with the normalized command, site
scope, document and tab identifiers, a short interpretation and a binding
fingerprint when applicable. For a successful saved route that begins with
a pane, it also keeps that single saved opener and its activation method.
It excludes dictation, sensitive requests, page snapshots, model text and screenshots. A new turn, timeout or microphone
restart discards the record. Without a matching record Iris says so.
Only explicit correction removes a paraphrase. The local host compares
the stored phrase, command, intent and implementation kind in a write
transaction. A changed binding stops correction. The original route,
built-in and other wording remain available.

In the original view, the teaching panel explains what Iris understood.
Before showing the replacement, you can close the previous route’s open pane
with its original toggle and demonstrate from there. You can also select a
view directly inside it. Iris includes the saved opener when it can match
the unique open toggle and verify that its aria-controls region contains
the selected control. Check the preview for the opener before saving.
Click the intended control or describe the destination without
a wake word. You can alternate speech and clicks. Check the original command,
proposed destination and steps before saying Yes within 12 seconds.
Refusal, interruption or expiry saves no replacement.
It does not restore the removed paraphrase. Iris may learn it again
through ordinary use. If a tab switch took you away from the original
document, Iris can remove that wording but cannot teach across tabs.
After a tab switch or a Haiku action that changes the document, Iris
ends the correction without offering teaching or repeating the original
command on the new page. Returning later does not reopen the prompt.
Cancelling a change to a previously confirmed route leaves that route
in place. Correction requests and replies stay out of diagnostics.

Only Yes saves a replacement demonstration in the personal navigation
database, scoped to the original wording, origin and application. It
takes precedence there and uses the existing replay and arrival checks.
Iris never generates extra synonyms for a correction. Run
`./check --correction` for offline Chromium tests on a weather drawer
and a library catalog, including replay after restart and draft protection.
