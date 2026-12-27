Build the simplest Iris that works for Giles. Trust Haiku for ordinary decisions. Protect a small number of explicit safety boundaries. Let actual use guide additional complexity.

When Iris fails, first ask **“What information or capability was Haiku missing?”** Check what Haiku could see and do before adding another rule in Python or JavaScript.

Keep Iris application-independent. Follow [.agents/skills/iris-generic/SKILL.md](.agents/skills/iris-generic/SKILL.md) for browser changes.

For the next trial, follow the [Iris 2.0.0 Beta 1 design](docs/iris-2.0.0b1.md).

See [claw.md](claw.md) for task and development privacy guidance.

## Decisions and safeguards

- Honour explicit, unique clicks and ordinary shortcuts locally. Trust Haiku to interpret unfamiliar pages, choose ordinary actions and ask for clarification. Avoid duplicating that judgement in Python or JavaScript.
- Sharing ordinary work context with Haiku for the user’s task is not a privacy blocker, even for unsent drafts when no editor has focus. Avoid per-editor heuristics and repeated approval for this sharing. Submitting a draft still requires permission.
- Enforce privacy, submission and destructive action permissions, dangerous-key checks, Stop and protection against duplicate execution locally. Haiku cannot waive these protections.
- For harmless failures, explain briefly and make retrying easy. When a valid request is refused, simplify or loosen the check while preserving safety boundaries. Avoid special cases.

## Voice testing

- Keep one small end-to-end suite in `tests/`. No unit tests. Keep legacy suites outside default discovery for reference. Exercise eSpeak audio, local recognition, the real native host and extension in disposable Chromium. Check visible outcomes.
- Write scenarios in terms of what the user says and what actually happens. A change of architecture alone should leave the scenarios intact. Keep setup and replay plumbing in the harness. Avoid assertions about private state, helper functions or the exact sequence of tools. Verify external guarantees such as no cloud call for local replay and no protected data leaving the browser or host.
- Keep exploratory trials on real T3 separate from the automated suite. Turn worthwhile discoveries into end-to-end regressions on synthetic pages, preserving the behaviour without copying live content.
- After [setup](CONTRIBUTING.md), use `uv run pytest` for offline replay and CI. Never fall back to live requests. Never use credentials in CI, even with flags or environment overrides.
- Use only synthetic pages and speech. Exclude secrets, personal profiles, microphones, desktop keys and real submissions.
- For routing, prompts, tools, observations, learning or dialogue changes, establish a live baseline and rerun `uv run pytest --live` locally on the final candidate without asking each time. Review that exact SHA.
- Refresh genuine Haiku responses only with `uv run pytest --record` locally. Preserve good recordings on failure. Review the diff for privacy and correct outcomes, then rerun offline before committing. Keep both paid modes explicit.

## Reviews

- Agree ordinary scenarios, acceptance criteria, safety boundaries and acceptable limitations before implementation. Use one independent reviewer, or two in round one for changes to the safety boundaries above.
- Prioritise common workflows, owner trials and demonstrated regressions. Preserve tested behaviour and hard safety boundaries. Prefer feedback and retry for recoverable mistakes. Speculation alone never justifies a blocker or restriction.
- Minimise new guards. Require a credible critical consequence, evidence of the failure path (offline reproduction counts) and a proportionate fix that preserves ordinary use.
- The lead decides what blocks. Block on demonstrated privacy breaches, unauthorised submissions, credible data loss or dangerous actions, missed agreed requirements, application-specific logic or regressions in common use, including saved routes and learned commands.
- Judge wrong targets by their consequences. Opening the wrong pane after a redraw is usually recoverable. Sending a draft to the wrong place blocks. A synthetic example can demonstrate harm, but explain why the scenario is credible and the proposed protection proportionate. Never require a live incident to establish serious risk.
- Ask Giles before changing agreed scope or materially changing everyday use, when safety and usability conflict, or when two fixes fail on the same problem. Explain the user-visible trade-off and recommend a choice.

## Iris workflow

1. Trial agreed behaviour in an isolated worktree. Run targeted offline checks and relevant live Haiku cases, then get focused independent review under the rules above before hands-free trials with Giles.
2. Only when Giles explicitly accepts the behaviour, freeze the tested commit and tree. Record the base, scope and evidence. Preserve the working implementation in logical production commits with tests and docs. Drop temporary debugging and dead ends.
3. Run the full [PR Supercycle](.agents/skills/pr-super-cycle/SKILL.md) on production branches and validate the combined result against the frozen tree. In parallel, start the next agreed iteration immediately from that snapshot in a separate worktree. Never assume scope or acceptance.

## Reuse dedicated threads

- Orchestration runs scoped issues in parallel in isolated worktrees via `pr-super-cycle`, follows the merge rules below and gives testing the SHA and version of the frozen, checked build.
- Testing guides the owner through one live test at a time, logs outcomes, updates matching issues or files new ones with sanitized evidence, and reports back to orchestration.
- Move side investigations to separate threads and continue testing without waiting.

## Local testing

Keep rapid trials outside the Chrome root checkout and off `testing`. Coordinate deployments with testing so only one listener is active. Keep the owner’s trial build stable until an agreed switch.

After reloading the extension, save any drafts and press Ctrl+R in each open test tab before reconnecting Iris. Verify dictation before testing.

Keep the Chrome root checkout on the local `testing` branch. Every change entering `testing` must be covered by a reviewed PR. Verify each PR's exact reviewed head SHA. You may merge multiple reviewed heads directly into `testing` if each merge completes automatically without conflicts. Run checks on the combined result.

Never edit files, make standalone commits, merge unpublished branch heads or resolve conflicts manually on `testing`. If integration needs changes, including conflict fixes, build metadata or test adjustments, put them through a reviewed PR before advancing `testing`.

Merging into `main` requires separate, explicit owner approval.
