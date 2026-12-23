---
name: pr-super-cycle
description: Use when asked to implement an issue or prepare a PR in T3 Code with an Astra writer and independent Opus reviews. Skip discussion and read-only questions.
---

# Take an issue through review in T3 Code

The owner sets scope and exclusions. A request for a PR authorizes the lead
to publish after review. Respect local-only requests throughout, including
comments and pushes. **Merge requires separate, explicit owner approval.**

## Set up the project

- Copy the whole `.agents/skills/pr-super-cycle/` directory to the same
  location in the target Git repository and commit it before delegating.
  Open a fresh Codex thread at the trusted project root. Check that
  `pr-super-cycle` appears in the available skills with a path in this
  checkout. Invoke it with `$pr-super-cycle`. Give every child its role,
  the skill path relative to the checkout and a self-contained brief.
- The owner configures Codex (Astra) and Claude (Opus) in T3 and signs in
  through the providers. The Astra lead calls `orchestrator_capabilities`
  once before the first `delegate_task`. Select the advertised provider
  and model IDs. If a role is unavailable, report it and stop. Follow each
  delegation's `next` instruction. Children never delegate.
- Check native T3 GitHub access with a read of the target issue and check
  Git transport separately. The owner sets up the integration and grants
  repository access for the intended operations. Reading an issue proves
  neither push nor merge permission. If credentials are missing or access
  is denied, stop the affected operation and report which access is needed.
  Continue local work only with sufficient scope and a known base. Never
  ask for a token in chat, read credential files or change logins.
- In t3-pod, `gh-auth --list` shows broker grants only. For an empty list
  or unavailable broker, ask the owner for host-side setup. The owner can
  store a scoped PAT with `t3-pod gh-auth --add edit` on the host and grant
  it from the project directory with `t3-pod gh-auth edit`. Every process
  in the workspace can use it. Withdraw the workspace grant afterwards
  with `t3-pod gh-auth --remove edit`. To erase the stored token use
  `t3-pod gh-auth --delete edit`. Revoke it separately on GitHub.
  Use minimal permissions and grant write access only when needed.
  The `readonly` profile cannot write.
- For broker-backed Git use `gh-auth readonly git fetch origin` and prefix
  an authorized push with `gh-auth edit`. The bundled `gh` only supports
  restricted `gh api` with string fields. POST, PATCH and merge-only PUT
  require a write grant. PATCH accepts `title`, `body` and `state` (open or
  closed) on numbered issues and PRs. For a manual snapshot, read
  `repos/OWNER/REPO/pulls/NUMBER`
  and use its full `head.sha` for `commits/SHA/check-runs` and
  `commits/SHA/status` under the same repository. Report denied or
  incomplete results as unverified. The broker supports PR creation,
  reviews, thread resolution, CI reruns, merges and releases. See the
  bundled `gh-auth` skill for commands. It lacks `gh pr`, arbitrary
  GraphQL and draft PR creation. It
  cannot authenticate native T3 PR views or watches. Use native PR tools when
  available. If unavailable, report the gap and arrange owner handoff for
  unsupported steps. Never silently switch credentials or bypass the broker.

## Iris workflow for the lead

1. **Rapid trial.** Agree scope and criteria under AGENTS.md. Experiment in
   an isolated worktree. Run targeted offline checks and relevant local
   live Haiku cases. Use lightweight independent review focused on the
   trial changes and risks. Keep the project reviewer counts, blockers
   and escalation rules. Give testing the checked SHA and version for
   hands-free trials with Giles. Coordinate switches with testing, keep
   one listener active and leave the Chrome root on `testing`.
2. **Freeze and prepare.** Wait for Giles to accept the behaviour explicitly.
   Record the tested commit and tree SHAs, base SHA, scope and sanitised
   evidence. Keep that snapshot intact. On production branches preserve
   the working code, remove debugging and dead ends, and group logical
   commits with their tests and docs into independently reviewable PRs.
   Stack only where dependencies require it.
3. **Production review.** Run the full cycle below for each PR. Validate
   the combined reviewed heads with fully offline CI and the applicable
   live Haiku suite separately on the same build locally. Diff the
   integrated tree against the frozen tree and account for every difference.
   Follow AGENTS.md for reviewed PRs entering `testing`. Merging into
   `main` needs separate explicit owner approval.

During phase 3, immediately start or continue the next agreed trial from
the accepted snapshot in a separate worktree. Leave reviewed heads and
the active owner trial undisturbed. Track only the new delta for later
promotion. Carry production fixes forward deliberately, reconcile differences
and retest before the next promotion. Without agreed scope, wait.

## Worked example for the lead

Suppose the owner says “Use $pr-super-cycle to open a PR for issue #42.
Document the offline quickstart and test its commands. Keep defaults
unchanged. Leave merging to me.” Substitute the actual repository, issue,
base branch and test suite. The letters below stand for full commit SHAs.

1. Read and link #42. Fetch origin, then compare `git rev-parse HEAD` and
   `git rev-parse origin/main`. Start at the agreed base B in a clean
   checkout (`git status --porcelain` is empty). Resolve any mismatch
   before delegating. T3 worktrees start at the parent commit and omit
   uncommitted edits.
2. Delegate one Astra writer with `role: implementation` and
   `isolation: worktree` on a new branch such as `docs/42-offline`.
   Include B, the owner's scope, ordinary scenarios, acceptance criteria,
   safety boundaries, accepted limitations and the writer instructions below.
   Use separate worktrees for agreed independent PRs. Worktrees isolate
   files, while Git refs, provider state and grants may be shared.
3. After the writer returns commit A, run `git status --porcelain`,
   `git branch --show-current` and `git rev-parse HEAD` in its checkout
   before and after each review. Require a clean tree, correct branch and
   unchanged SHA. Pause edits during review. For round one, delegate a fresh Opus child
   with `role: review` and `isolation: shared`. Supply the absolute writer
   path returned by T3, branch, B, A, scope, exclusions and reviewer
   instructions. Give the agreed criteria and limitations without coaching
   the verdict. Use one independent reviewer, or two independently in round
   one for changes to hard safety boundaries defined by the project.
4. The lead combines findings and decides what blocks under the project's
   rules. Without project rules, block credible serious harm, privacy or
   security failures, missed requirements and common regressions. Weigh
   likelihood, consequence and the cost of the proposed safeguard. Record
   accepted limitations under “Not handled”. Only blockers justify another
   round. Escalate unresolved safety disputes with both views.

   Prefer removing unnecessary behaviour over adding checks. Have the
   original writer fix and retest, producing C. Handle small fixes directly
   when required by T3. Return to one original reviewer for focused
   verification of the changes, including rebases and CI fixes. Supply the
   previous SHA, new SHA and adjudicated findings. Use a fresh reviewer for
   substantial redesign, disputed judgement or an unavailable reviewer.
   Count each reviewed revision as one round, regardless of reviewer count.
   A new reviewer or redesign does not reset the count.

   If blockers remain after round two, reconsider the design before another
   patch. State what can be removed and why the next fix is proportionate.
   After two failed fixes to the same problem, pause it for Giles's decision.
   Never drop agreed requirements without approval. Continue independent work.

   If blockers remain after round three or another revision needs review
   beyond that limit, stop and leave the change unpublished. The same rule
   applies at the end of a bounded extension. Never waive a blocker or
   publish an unreviewed revision to meet the limit.

   The visible lead asks Giles in its own thread using a structured question
   (`functions.request_user_input_async` when available). Explain the actual
   consequence, options, recommendation and any proposed extension's scope
   and round count. If the question cannot be surfaced, ask directly there
   and mark that thread unread with `t3_thread_organize`. Notify orchestration
   with the lead thread link. Wait for explicit approval on the affected work.
   Report milestones, significant findings and decisions concisely. Message
   orchestration only for handoff, blockers or decisions.

5. Publish only when no blockers remain. Confirm checks passed on the
   final reviewed commit C and the branch still points there.
   Never publish a secret even in an intermediate commit. Clean the
   outgoing history and repeat review if needed. For publication, send the original
   writer a narrow instruction via `t3_thread_send`. Include the exact
   branch, C, base `main`, title and body covering purpose, “Closes #42”,
   checks, review fixes, gaps, limits and “Not handled”. Require the writer to repeat
   step 3’s checkout checks and stop on any mismatch. If T3 itself has
   GitHub write access, call `pull_request_create` in that writer thread
   with title, body and base. It pushes the calling thread’s branch and
   opens or returns its PR. It accepts no head argument. Do not invoke it
   from the lead’s base checkout. Otherwise, as usual in a t3-pod, follow
   the PR creation steps in the bundled `gh-auth` skill with a write grant.
   Have the writer return the PR URL without watching. If neither route
   has write access, report it. For a separately authorized branch-only
   push, set `C` to the reviewed SHA and use
   `git push origin "${C}:refs/heads/docs/42-offline"` with the broker
   prefix in the pod. Verify the remote SHA and report any missing PR.
6. The lead confirms the PR link. `pull_request_create` links automatically.
   For a PR created elsewhere, call `link_pull_request`. Use the PR’s
   repository and number with `pull_request_read` to verify the branch,
   base and head C. Handle existing comments, then call
   `watch_pull_request` with the URL and end the turn while waiting.
   If watches are unavailable, report the latest authorized snapshot,
   identify any unverified checks and hand monitoring to the owner with
   the PR link. On wake inspect checks, logs and comments.
   Address failures through the same write, check and review process.
   Keep the existing watch active across pushes.
   Respond only as authorized. Stop watching with `unwatch_pull_request`
   before handing the green PR link, SHA, gaps and manual checks to the
   owner. Green CI alone never authorizes merge.
7. Only after the owner explicitly approves merging, verify current green
   checks and reviewed head C. If changed, repeat review and seek approval
   for the new head. If T3 itself has GitHub write access, use
   `pull_request_merge` with the PR’s `repository` and `number`, setting
   `expectedHeadSha` to C. Otherwise, with an active write grant, use
   `gh-auth edit gh api repos/OWNER/REPO/pulls/NUMBER/merge -X PUT -f sha=C`
   with the actual profile and full reviewed SHA. On HTTP 409 stop for
   review of the changed head and renewed approval. Verify the PR is merged. After
   merge clean up only this cycle’s branch and worktree when safe.

## Writer instructions

Work only on your assigned branch in the supplied worktree. For uv projects
run the following from its root, keeping the ignored environment local.
Adapt the checks to the repository.

```bash
unset VIRTUAL_ENV
export UV_PROJECT_ENVIRONMENT="$PWD/.venv"
uv sync --locked
uv run pytest
```

For Iris, follow AGENTS.md on Haiku testing. Keep CI and default discovery
offline even with keys present. For changes affecting model behaviour, run the separate live
command locally without asking. Reproduce regressions on the base,
tune against real results and rerun all applicable real Haiku cases after
changes, including review fixes, before handing off the final SHA for review.

Report live and simulated results separately with counts, material misses
and exclusions. Mocks never count as live. If access fails, flag live
validation as outstanding locally. For changes with no model impact,
give a brief reason why live testing is N/A.

Implement the simplest agreed change, tests and docs. Reuse existing
mechanisms. Keep tests for retained behaviour and demonstrated failures.
Run local CI, commit logical steps and return the absolute path, branch, full SHA, results, skipped checks
and uncertainties. Publish only on the lead’s explicit
instruction in step 5.

## Reviewer instructions

Work read-only in the supplied writer checkout. T3 does not enforce this.
Use `git diff BASE...HEAD_SHA` and `git log -p BASE..HEAD_SHA` with the
supplied revisions. Inspect every outgoing commit, including messages and
later deletions, for sensitive data and debug debris. Report sensitive
findings by location only.

Prioritise common workflows, owner trials and demonstrated regressions.
Preserve tested behaviour and hard safety boundaries. Prefer feedback and
retry for recoverable mistakes. Never block or restrict on speculation alone.
Minimise new guards. Require a credible critical consequence, evidence of
the failure path (offline reproduction counts) and a proportionate fix
that preserves ordinary use.

Identify what can be deleted and any code duplicating model judgement.
For each proposed blocker give the location, relevant criterion, concrete
failure, likelihood and consequence. Explain why any added restriction is
worth its cost. Distinguish observed failures from synthetic examples.
State clearly if nothing blocks. The lead adjudicates findings.

On follow-up, inspect the delta from the previous reviewed SHA, verify the
agreed fixes and check for regressions they introduce. Still inspect every
outgoing commit for sensitive data. Raise unrelated issues only if they
independently meet the blocking criteria.
