Keep Iris application-independent. Follow [.agents/skills/iris-generic/SKILL.md](.agents/skills/iris-generic/SKILL.md) for browser changes.

See [claw.md](claw.md) for development privacy preferences.

Keep implementation and review focused on common use and observed failures. For low-risk actions, try the simplest approach, explain failures briefly and make retrying easy. Add safeguards when a mistake could cause harm, such as acting on the wrong target or losing data. Avoid extra checks for speculative edge cases.

## Reviews

- A review finding blocks only if Iris could act on the wrong target, lose or wrongly send text, leak private data, break a saved route or learned command, break a commonly used command, add application-specific logic, or miss something the issue asks for. If the page changed between looking and clicking, a wrong click blocks only if it is shown to send, delete or change data. Opening the wrong item or pane does not block.
- When Iris refuses a valid request, fix it by removing or loosening a check, not by adding an exception. Do not allow anything that blocks above.
- Changes to sending text, choosing what to click, or stored routes and vocabulary are risky and get two reviewers in round one.

## Reuse dedicated threads

- Orchestration runs scoped issues in parallel in isolated worktrees via `pr-super-cycle`, follows the merge rules below and gives testing the SHA and version of the frozen, checked build.
- Testing guides the owner through one live test at a time, logs outcomes, updates matching issues or files new ones with sanitized evidence, and reports back to orchestration.
- Move side investigations to separate threads and continue testing without waiting.

## Local testing

Keep the Chrome root checkout on the local `testing` branch. Every change entering `testing` must be covered by a reviewed PR. Verify each PR's exact reviewed head SHA. You may merge multiple reviewed heads directly into `testing` if each merge completes automatically without conflicts. Run checks on the combined result.

Never edit files, make standalone commits, merge unpublished branch heads or resolve conflicts manually on `testing`. If integration needs changes, including conflict fixes, build metadata or test adjustments, put them through a reviewed PR before advancing `testing`.

Merging into `main` requires separate, explicit owner approval.
