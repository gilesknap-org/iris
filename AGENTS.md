Build the simplest Iris that works for Giles. Trust Haiku for ordinary decisions. Protect a small number of explicit safety boundaries. Let actual use guide additional complexity.

Keep Iris application-independent. Follow [.agents/skills/iris-generic/SKILL.md](.agents/skills/iris-generic/SKILL.md) for browser changes.

See [claw.md](claw.md) for development privacy preferences.

## Decisions and safeguards

- Honour explicit, unique clicks and ordinary shortcuts locally. Trust Haiku to interpret unfamiliar pages, choose ordinary actions and ask for clarification. Avoid duplicating that judgement in Python or JavaScript.
- Enforce privacy, submission and destructive action permissions, dangerous-key checks, Stop and protection against duplicate execution locally. Haiku cannot waive these protections.
- For harmless failures, explain briefly and make retrying easy. When a valid request is refused, simplify or loosen the check while preserving safety boundaries. Avoid special cases.

## Voice testing

- Keep one small end-to-end suite in `tests/`. No unit tests. Keep legacy suites outside default discovery for reference. Exercise eSpeak audio, local recognition, the real native host and extension in disposable Chromium. Check visible outcomes.
- After [setup](CONTRIBUTING.md), use `uv run pytest` for offline replay and CI. Never fall back to live requests. Never use credentials in CI, even with flags or environment overrides.
- Use only synthetic pages and speech. Exclude secrets, personal profiles, microphones, desktop keys and real submissions.
- For routing, prompts, tools, observations, learning or dialogue changes, establish a live baseline and rerun `uv run pytest --live` locally on the final candidate without asking each time. Review that exact SHA.
- Refresh genuine Haiku responses only with `uv run pytest --record` locally. Preserve good recordings on failure. Review the diff for privacy and correct outcomes, then rerun offline before committing. Keep both paid modes explicit.

## Reviews

- Agree ordinary scenarios, acceptance criteria, safety boundaries and acceptable limitations before implementation. Use one independent reviewer, or two in round one for changes to the safety boundaries above.
- The lead decides what blocks. Block on demonstrated privacy breaches, unauthorised submissions, credible data loss or dangerous actions, missed agreed requirements, application-specific logic or regressions in common use, including saved routes and learned commands.
- Judge wrong targets by their consequences. Opening the wrong pane after a redraw is usually recoverable. Sending a draft to the wrong place blocks. A synthetic example can demonstrate harm, but explain why the scenario is credible and the proposed protection proportionate. Never require a live incident to establish serious risk.
- Ask Giles before changing agreed scope or materially changing everyday use, when safety and usability conflict, or when two fixes fail on the same problem. Explain the user-visible trade-off and recommend a choice.

## Reuse dedicated threads

- Orchestration runs scoped issues in parallel in isolated worktrees via `pr-super-cycle`, follows the merge rules below and gives testing the SHA and version of the frozen, checked build.
- Testing guides the owner through one live test at a time, logs outcomes, updates matching issues or files new ones with sanitized evidence, and reports back to orchestration.
- Move side investigations to separate threads and continue testing without waiting.

## Local testing

Keep the Chrome root checkout on the local `testing` branch. Every change entering `testing` must be covered by a reviewed PR. Verify each PR's exact reviewed head SHA. You may merge multiple reviewed heads directly into `testing` if each merge completes automatically without conflicts. Run checks on the combined result.

Never edit files, make standalone commits, merge unpublished branch heads or resolve conflicts manually on `testing`. If integration needs changes, including conflict fixes, build metadata or test adjustments, put them through a reviewed PR before advancing `testing`.

Merging into `main` requires separate, explicit owner approval.
