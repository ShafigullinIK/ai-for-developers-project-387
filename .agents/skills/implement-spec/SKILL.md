---
name: implement-spec
description: "Implement the result of /to-spec and /to-tickets in code."
disable-model-invocation: true
---

You have been provided a spec. This spec should have tickets associated with it, describing how to implement the spec.

The issue tracker should have been provided to you. If not, tell the user to run `/setup-matt-pocock-skills`.

The goal is the entire spec implemented on a single **integration branch**, with every ticket resolved the way the issue tracker closes work.

## OpenCode in GitHub Actions

When running in the OpenCode comment workflow, use the prepared branch as the integration branch. Read the original issue, the specification, the owner's approval and the linked tickets. Follow the [GitHub Actions instructions](../../../AGENTS.md#opencode-в-github-actions) for publishing.

Use one session and implement ready tickets in dependency order in the prepared checkout. Skip local worktrees, extra agent sessions and branch merges. For each ticket, demonstrate the failing test before the fix, check the neighboring behavior, run the relevant tests and commit with Conventional Commits. Keep the results for the PR description. Stop and report any unresolved blocker.

Review the combined diff with the code-review skill and run `mise run check`. Fill in the [PR template](../../../.github/pull_request_template.md), including links to the approval and test evidence. Open one draft PR from the issue or update the current PR when responding to feedback. Leave the next decision to the owner. The local steps below apply outside this workflow.

The tickets are not a list of steps. They are a **task graph** with blocking relationships between them. This means there is always a **frontier** of tickets which are ready to be grabbed.

Delegate all hands-on work, including debugging, to subagents, each started with a fresh context window.

Communication to and from subagents should be sparse. Communicate primarily through **context pointers**: to the spec, tickets, research notes, and previous commits. Don't duplicate information already available via pointers.

**Implementer subagents** should be run in the background where possible for maximum concurrency.

## Steps

1. Read the spec and tickets to understand the task graph. Use the [project's readiness criteria](../../../docs/agents/issue-tracker.md#критерии-готовности) to decide which tickets can start. Confirm their blockers are closed in the tracker before dispatching them.

2. (optional) Use an **exploration subagent** to conduct any exploration required by the tickets - relevant codebase files or external documentation. Ensure the exploration subagent can save files - it should save its markdown notes in a directory outside the repo, accessible by all future subagents. This lets **implementer subagents** focus on implementation rather than exploration.

3. Create the integration branch. If the issue tracker closes work through PRs, or the user asks for one, open a draft PR after the first merge in step 5 (a branch with no commits ahead of main can't open one), marked as closing the spec and tickets.

4. Use a fresh **implementer subagent** for each ticket. Open or resume its dedicated worktree before editing, following the [project's worktree guide](../../../docs/agents/worktrees.md). Each implementer subagent:
   - brings the integration branch changes into its ticket branch before editing, preserving existing local work;
   - calls the Skill tool with `tdd` to build the ticket;
   - merges the integration branch tip into its own branch before reporting done

5. Once an **implementer subagent** completes, merge its work to the integration branch with a **merger subagent**.

6. Recheck the **frontier** against the tracker before dispatching more implementers. When all remaining tickets have open blockers, report those blockers and resume once they are closed.

7. Once all tickets are complete, call the Skill tool with `code-review` on the integration branch. Fix issues raised by code review and run `mise run check` successfully on the resulting integration branch.

8. If a draft PR exists, update its body with the check results and keep the closing references. Otherwise, resolve each ticket the way the issue tracker closes work, and report the integration branch.

9. Follow the [project's worktree cleanup steps](../../../docs/agents/worktrees.md#публикация-и-завершение) after the changes land.
