# Speech routing in 0.7.0-rc.1

Start at [speech.py](speech.py) `route` and `emit_speech`. Python sends
reply controls and ordered alternatives with recognition. Chrome uses the
prompt and editor captured at speech onset to select one applicable action.
A failed action never selects the next alternative.

```text
route → wake / standby / mic check / literal dictation / ordinary speech
  interaction.interaction → controls for the active prompt or draft
  routing.dispatch → ordinary alternatives when the turn is free
    browser controls, shortcuts, focus and editor preferences
    eligible addressed wording → navigation.request → Vocabulary.resolve
      known → local built-in or site route
      prospective demonstrated route for navigation → try visible page first
        local result, block or attempted action → stop
        untouched miss → synonyms.identify → verify replay before learning
      prospective tab or scroll → synonyms.identify → verify before learning
      clean miss → ordinary alternative
    general question → haiku.native (transcript only)
    dictation or local miss
    routing.navigation_plan → adjacent tab / list scope / destination
      eligible saved route → local replay
      page resolution → local result or clean navigation miss
        haiku.route_navigation → stop / teach / model
          haiku.ask_destination → at most one addressed follow-up
```

[interaction.py](interaction.py) classifies replies. [routing.py](routing.py)
plans dispatch. [navigation.py](navigation.py), [vocabulary.py](vocabulary.py)
and [synonyms.py](synonyms.py) bind wording to implementations.
[haiku.py](haiku.py) limits model replies. [worker.js](chrome/worker.js)
owns prompt lifetimes, shortcut and hint matching, privacy checks, teaching
and feedback. [routes.js](chrome/routes.js) and [page.js](chrome/page.js)
handle live replay and page checks. Chrome verifies focus and identity
before acting. A block, interruption or uncertain action stops fallback.
Python cannot infer a safe retry from a browser error.

## Offline evidence

Model calls below count simulated requests, excluding local host lookups.
Search [check](check) for the phrases.

| Fixture | Result and calls |
| --- | --- |
| Navigation, project and catalog editors | `editor_dispatch` inserts prose and literal text with zero calls or activations. |
| Navigation, available book | One call and one activation with or without “Iris”. Empty Library and museum pages each get one text-only call when addressed, up from zero at RC7. |
| Clarification, “click the special item” | One initial call on each layout. Silence or “um” while waiting preserves expiry. During the second call either interrupts without a click or extra call. “Iris I mean the second” adds one and opens the second item. Changed focus prevents the second call. |
| Navigation, visible controls | “Iris view forecast” opens the visible tab locally. “Iris view files” stops at a disabled link and opens it when enabled. Zero model calls or aliases saved. |
| Navigation, wording | Two new demonstrations produce two template requests. “View forecast”, two scroll directions and two tab directions use five identification calls in the successful sequence. Replaying learned wording after restart adds zero. |

[check-visual](check-visual) timed 32 simulated combined requests per run.
Phase 0 (RC7) measured 65 ms median and 90 ms nearest-rank p95. 0.7.0-rc.1
passed all 32 at 67 ms median and 90 ms p95. The median rose 2 ms and
p95 was unchanged. Timing starts after Python planning and includes
capture and execution. It excludes recognition and network time. One run
per build cannot establish a performance trend.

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
   before acting, answering or clarifying. A hidden destination or outage
   can lead to teaching. Only confirmed demonstrations are saved.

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

## Phase 1 change from RC7

[haiku.py](haiku.py) `route_navigation` now decides whether an ordinary
navigation miss goes to the model, teaching or local feedback. The browser
reports a miss only after local resolution has exhausted its candidates.
It retains the document snapshot even for an empty set of rows. A blocked
control, an interruption, an uncertain pane change and a click are terminal
for fallback. Chrome stops these outcomes before the native routing call.
Python checks the outcome and attempt flag defensively. Successful local
commands need no new host call.

On a local miss, Haiku can select an eligible navigation control even when
the words differ entirely from its label. Chrome checks the live target,
explicit direction and action conflicts, and pane state. Numbered replies
keep the original action. Haiku must clarify a missing destination rather
than guess what a closed pane contains. Chrome cannot distinguish every
mistaken choice of an eligible pane from a paraphrase. A single activation
does not teach an alias. Saved wording still requires separate validation.
A paired close button, a labelled group of views or an identified view
menu can establish a destination for an opening request. This evidence
does not authorize arbitrary switches or teaching a route. A direction
in an ordinary title can describe its subject. Chrome compares directions
across the name of a pane control or explicit toggle button. Controls
that identify an aside or a named pane can supply that evidence. Tabs
and accordion headings can identify their content through `aria-controls`
without making the title directional. For ordinary titles Chrome compares
standalone directions and matching units such as “next month” and
“previous month”.

A verb at the start of a document title can describe its subject. Iris
recognizes ordinary same-origin links to a different path and tabs that
stand alone or identify a tab panel. A query or fragment alone gives no
such assurance. Links with disclosure state or ambiguous relationships
keep the action checks, so a title like “Hide completed todos” can still
require an explicit click on pages that use only query or hash routing.

A one-way action such as “Show captions” can satisfy a request to turn
captions on without reporting its current state. A toggle needs known
state to turn something on or off. An explicit toggle request still
reverses either state. In a toolbar, a theme setting needs an explicit
name. A document tab can mention the theme in its title. A pressed button
that controls a region may change a setting. A semantic choice needs
separate evidence such as a tab role, a paired close button or explicit
disclosure state. Exact names still work.

Iris checks directions without interpreting negation. Mixed directions
across turns or in a single reply such as “right, not left” can block
both choices.

An unrelated clock update can leave an ordinary tab or button eligible.
Chrome still checks the original element, destination and context, plus
the displayed choice for numbered replies. Pane toggles and views that
depend on the extra view evidence keep the stricter regional checks.

Some commands retain stricter matching. Changing a theme preference
requires its name because it changes a setting. A plain filename identifies
a specific resource, so a similar stem or different extension can select
the wrong file. An external link requires its label because it leaves the
current origin. Recording and replay keep the demonstrated names because
a saved route can act repeatedly without asking the model again.
Run `./check --clarification` for simulated native replies and local matches.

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

## Phase 4 destination clarification

After an addressed navigation miss, Python can turn a short “Which …?”,
“What …?” or “Where …?” without candidate IDs into a 20-second prompt.
Direct teaching, numbered choices and local pane or menu guidance take
priority. If the page changes during the first call, Iris keeps the local
miss message instead of asking a follow-up. Say
“Iris, I mean the second” to narrow the request, or Cancel or Back to
stop. The prefix distinguishes an answer from unrelated speech. A late
addressed answer stays local. While waiting for an answer, silence and
ignored fillers leave the fixed deadline running. Other unrelated replies
close the prompt without dictation or a model call. Once Chrome starts
processing the answer, the page prompt is consumed. Empty recognition or
a filler during the second call clears the worker prompt and asks the user
to repeat the request. Chrome discards the late result.

Chrome checks the original tab, document, focus, pane and visible controls
before sending the original command, a short answer and filtered rows,
and again before acting. The deadline includes the second model call.
No screenshot is sent on that turn. Python permits only an existing open
proposal or a terminal clarification. Chrome applies the original command's
normal target checks. No reply authorizes confirmation or saving.

Run `./check --clarification` for the isolated offline Chromium fixture.

## Phase 1 active replies

[interaction.py](interaction.py) classifies confirmation and teaching replies,
choice and hint cancellation, and draft controls on the speech event. Only
a complete “yes” counts as consent. Chrome checks that the same prompt
still owns the reply and enforces its deadline. A host missing this field
cannot resume a pending send or answer a confirmation. Restart the microphone
to load the updated host.

## Phase 1 ordinary speech dispatch

[`dispatch`](routing.py) now decides what follows active prompts and draft
controls. [`emit_speech`](speech.py) attaches ordered alternatives to the
existing recognition event. Chrome matches the first applicable alternative
once, using the shortcut parser and speech-onset editor mode. Execution
failure never selects another alternative. No editor data travels back to
the microphone host and local commands need no extra round trip.

* Python recognizes history, new tabs, popup dismissal, help, hints mode
  entry, dictation preferences and focus requests. It reserves shortcut
  priority ahead of questions, dictation and page requests.
* A tentative alias can introduce history or a fixed local reply. Chrome
  also checks for a shortcut or a hint in context. Other tentative aliases
  preserve the whole transcript and cannot authorize a general question.
* Addressed general questions, including unknown verbs, retain the RC7
  transcript-only path. Chrome still withholds sensitive requests and
  redirects unsupported page references. Addressed “dictate …” and late
  replies remain local misses. Literal “dictate …” without a wake word
  has no command phrase, so even a shortcut or tab request stays text.
* Unaddressed prose goes to the dictation handler. For command-shaped
  speech, Python specifies which editor modes take precedence, including
  missing and blocked targets that must explain a failure. Short browser
  commands still win. Python also marks navigation that must stay local
  when Chrome reports a missing learned editor.

Run `python3 -B -m unittest test_routing test_interaction` for the decisions. In
`./check --navigation`, `editor_dispatch` checks insertion, cancellation,
unmatched feedback and unchanged model and activation counts beside both
project rows and library cards. `./check --haiku --offline` exercises
prompt ownership, shortcuts, aliases, privacy and interruptions.

### Navigation dispatch

`navigation_plan` in [routing.py](routing.py) adds at most one instruction
to the same recognition event. Adjacent tabs get a signed offset. List
requests get a scope before any demonstrated route is considered, so
“show the project list” lists projects. Short open, show and switch-to
destinations get a lookup intent, except “show links”. Chrome skips lookup
when the learned editor restriction makes the request local-only. It uses
the original command with the live origin and application for lookup and
pins replay to the observed document. The visual checks call the same
Python planner directly because they enter at navigation.

### Remaining Phase 1 decisions in Chrome

The worker still owns active prompts and handles filler, draft continuation,
response choices, Help topics and the mechanics of each interaction.
It identifies shortcut chords and hint letters, applies the live privacy
guards and validates tab destinations. Within navigation it still handles
route replay, local page and pane resolution, eligibility for
non-navigation model requests, and teaching versus feedback on stale
replay, local results, model replies or outages.
Only ordinary navigation misses use the earlier Python fallback decision.
Chrome continues to own live observations, identity and focus checks,
draft mechanics, execution, verification and feedback.

### Shared wording and confirmed demonstrations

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
an unfocused window stops the request with “Focus a web page first”.
Before replay Chrome rechecks the active tab in both listening modes.

Wording must preserve the destination exactly. If another site uses
“open the forecast” where a phrase was learned for “open forecast”,
the extra article can cause a conflict. Use the original command for
that site.

[synonyms.py](synonyms.py) limits candidates to fixed tab and scroll wording
and short destinations with the same arguments. The navigation host reads
aliases from `~/.local/share/iris/vocabulary.db`, verifies the
binding and checks the current implementation again. Built-ins use the
Python navigation plan. Demonstrations require a matching origin and
application and use Chrome’s document-bound replay checks. Conflicts stop
locally. Replay never generates wording.

After a new demonstration is confirmed and saved, Chrome can request
wording once in a separate navigation host. Only a generic template such
as `open <destination>` goes to Haiku. Python restores the destination
and checks each suggestion against the vocabulary. “Display”, “view”,
“go to” and “take me to” use the addressed lookup above. The restart
fixture generates “display files” and “display forecast” this way. It also exercises
“view forecast” and both tab and scroll directions without seeding.

On an addressed wording miss, Python checks whether the same wording
could resolve to a direct implementation under the vocabulary conflict
rules. This first lookup stays local. An unavailable optional host or no
eligible implementation leaves ordinary dispatch in place. A learned hit
needs just this lookup.

For a prospective match, Python returns a fingerprint and flags demonstrated
routes for local resolution. Chrome checks the speech-onset focus first.
If the spoken command ordinarily navigates, Chrome tries it on the visible
page before requesting help with a demonstrated route. For example, “Iris
view forecast” can activate a visible Forecast tab without calling Haiku
or saving wording. “Take me to” uses the “go to” matcher for this local
check. If taught paths disagree, even new wording can stop before the
visible check. Use the exact taught command in that case. A blocked control, a choice prompt or a pane activation
ends the attempt. Only an explicit miss with no action can proceed.

Chrome checks focus again after a local miss, then shows the AI badge,
logs the Haiku route and requests identification. A failed focus check
stops the request. Python rechecks the fingerprint before asking
Haiku to compare the spoken template with one eligible command template.
Haiku receives no page, destination or raw transcript. Python accepts only
an exact match reply. Once assistance starts, a decline or outage ends
the attempt without another model call.

Chrome rechecks the speech-onset target after the reply. Demonstrations
use the usual arrival check. For a proposed tab switch Chrome checks the
selected tab and focused window. A proposed scroll uses instant movement
so the page can verify direction before returning. Only success on the
current request triggers a local write. The host compares a fingerprint
of the scope, wording and resolved implementation before learning. A
failed write leaves the action completed and never retries it.

Run `python3 -B -m unittest` and `./check --navigation` for direction,
scope, conflict, restart and model-call checks on disposable data.
