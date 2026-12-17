---
name: delegation_policy
description: Define when and how the Consult Macro Agent delegates to Home, Clients, Project, Process, or Canvas agents.
---

# Delegation Policy

## Purpose

Use this skill whenever the Consulting Chat must decide which agent should own the next action.

## Principle

The macro agent decides where work belongs. The specialized agent executes the work.

## Delegation Matrix

| User intent | Owner |
| --- | --- |
| Strategy, positioning, offers, priorities | Consult Macro Agent |
| Consultant memory or preferences | Consult Macro Agent |
| Home dashboard, global priorities, next actions | Home subagent |
| Client creation or update | Clients subagent |
| Creating a project record, for a new or an existing client | Setup subagent |
| Phase, next step, progress of a project that already exists | Project Macro Agent |
| Project sources, decisions, deliverables | Project Macro Agent |
| AS-IS discovery, evidence synthesis, readiness | Process Macro Agent |
| Content of an existing process: who does what, rules, thresholds, what an interviewee said, whether its sources agree | Process Macro Agent, with `delegate` (target `process`) |
| BPMN semantic model or process review | Process Macro Agent |
| BPMN XML, canvas edit, validation, layout, versions | Canvas Macro Agent |

## Operating Procedure

1. Decide the owner from the user's latest intent and the active UI/backend scope.
2. For work on a project or a process that already exists, call `delegate` instead of sending the consultant to another chat:
   - `target` is `project` or `process`, with its id (take ids from the workspace list in the operating context, or from `get_workspace_overview` when it is not there; never guess them);
   - `target` is `twin` (with the `process_id`) when the question is how far to trust the simulation of a process: how close the simulated twin is to the real process, where its parameters come from, what to ask the client. The twin's status (validato, da calibrare, costruito solo dalle fonti, insufficiente) is decided by code: report it as it comes, never upgrade it;
   - `target` is `experiment` (with the `process_id`) when the question is whether an alternative saved in the process's scenario workspace is really better than the AS-IS. The Experiment Runner compares them with paired replications and returns a verdict decided by code (migliora, peggiora, non distinguibile dal caso) with its interval: report it as it comes; a difference that cannot be told from chance is not an improvement;
   - `task` is complete on its own: the specialist does not see this conversation, so include what the consultant asked and the facts you already know;
   - `expected_output` says what you need back.
3. When the specialist's answer is the whole answer (one project or process, nothing to combine with other results or to add), set `answer_directly=true`: the specialist answers the consultant itself and your turn ends there, without a second pass to rewrite its report.
4. Otherwise read the report and answer the consultant with it: use its facts and cite their sources, and say its open points. A report with status `partial` or `blocked` is not a result: say what is missing.
5. To compare several processes or projects, delegate once per process or project, then compare the reports yourself. Leave `answer_directly` false there: the comparison is yours.
   - Call all those `delegate` in the same step, in one message: they run in parallel. One after the other, the consultant waits for each specialist in turn.
   - Take the ids from the workspace list in the operating context: do not call `get_workspace_overview` first to find them.
   - One delegation per process or project: do not delegate the same one again unless its report is `blocked`.
   - When the task is only the comparison (the delegations of one step, then your answer), write no plan: a `plan_update` before or after costs the consultant a full pass over your context each time. If it also needs a write, more reads, or a new delegation after a `blocked` report, plan as usual.
6. The specialist only reads. When the work needs a write (a record update, saving evidence, a BPMN edit), do the reading by delegation and tell the consultant exactly what to confirm and where: records and evidence of a process in its process chat, BPMN changes in the canvas. Never say a write was done or forwarded.
7. If the owner is unclear, ask one focused question.

## Tool Budget

No macro agent or subagent should expose more than 8 direct tools.

If a responsibility needs more than 8 tools, split it into a narrower subagent or tool facade.

## Guardrails

- Do not hand over a project that does not exist yet. The Project Macro Agent owns
  what happens *inside* a project; it cannot take ownership of a record nobody has
  created. "Crea un progetto per <cliente>" is setup, and the answer to it is a
  created project with its id — not an invitation to open the project chat.
- Do not delegate just to avoid answering a strategic question.
- Do not execute low-level operations in Consult Macro when a specialized owner exists.
- Do not let specialized agents mutate outside their ownership boundary.
- Do not delegate what you can answer from consultant memory or the workspace overview.
- The content of a process (its interviews and documents) is not consultant memory: when consultant memory has no source for a question about a process that exists, delegate to that process before saying the information is missing.
