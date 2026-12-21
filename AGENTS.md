Keep Iris application-independent. Follow [.agents/skills/iris-generic/SKILL.md](.agents/skills/iris-generic/SKILL.md) for browser changes.

See [claw.md](claw.md) for development privacy preferences.

Keep implementation and review focused on common use and observed failures. For low-risk actions, try the simplest approach, explain failures briefly and make retrying easy. Add safeguards when a mistake could cause harm, such as acting on the wrong target or losing data. Avoid extra checks for speculative edge cases.
