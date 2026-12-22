Keep Iris application-independent. Follow [.agents/skills/iris-generic/SKILL.md](.agents/skills/iris-generic/SKILL.md) for browser changes.

See [claw.md](claw.md) for development privacy preferences.

Keep implementation and review focused on common use and observed failures. For low-risk actions, try the simplest approach, explain failures briefly and make retrying easy. Add safeguards when a mistake could cause harm, such as acting on the wrong target or losing data. Avoid extra checks for speculative edge cases.

## Reuse dedicated threads

- Orchestration runs scoped issues in parallel in isolated worktrees via `pr-super-cycle`, follows the merge rules below and gives testing the SHA and version of the frozen, checked build.
- Testing guides the owner through one live test at a time, logs outcomes, updates matching issues or files new ones with sanitized evidence, and reports back to orchestration.
- Move side investigations to separate threads and continue testing without waiting.

## Local testing

Keep the Chrome root checkout on the local `testing` branch. Every change entering `testing` must be covered by a reviewed PR. Verify each PR's exact reviewed head SHA. You may merge multiple reviewed heads directly into `testing` if each merge completes automatically without conflicts. Run checks on the combined result.

Never edit files, make standalone commits, merge unpublished branch heads or resolve conflicts manually on `testing`. If integration needs changes, including conflict fixes, build metadata or test adjustments, put them through a reviewed PR before advancing `testing`.

Merging into `main` requires separate, explicit owner approval.
