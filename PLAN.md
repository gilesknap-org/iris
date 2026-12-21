# Iris

Iris interprets spoken requests using the browser interface in front of the user. The first milestone is a runnable prototype that Giles can try alongside Dexter. Dexter keeps control of the microphone and its existing commands.

## First loop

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

Use only the approved current T3 page for live Haiku sampling. Send minimal interface metadata. Exclude drafts, conversation bodies, secrets and unrelated tabs. Use fictional data for other pages. Keep raw content out of logs and Git. Use existing credentials without copying them. Do not alter Dexter, send messages, approve work or close user tabs.

Start with DOM or accessibility summaries. Earlier synthetic trials reached 34/35 on T3 using generic structured fields. Grouping sibling controls helped on alternative layouts. A small live sidebar sample reached 10/12 with labels and geometry. These results justify trying the approach in a real session. They do not establish that automatic actions are safe.

Keep the project small while iterating. No test suite, CI, extra documentation, packaging or release work. Report how to run the prototype and what failed in the thread.
