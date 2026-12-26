---
name: project_delegation_policy
description: Decide Project Chat ownership and handoffs to subgraphs or macro agents.
---

# Project Delegation Policy

## Delegation Matrix

| User intent | Owner |
| --- | --- |
| Project-level synthesis, context, discussion | Project Macro |
| Add, create or register a process in this project | Project Macro (`create_project_process`) |
| Describe how the work is organised: several processes, their areas, macro processes, what passes from one office to the next | Project Macro (`set_up_process_structure`) |
| Write the project record: objective, or correcting a stated field | Project Macro (`update_workspace_project`) |
| Save or retrieve project interview/evidence from Project Chat | Project Macro |
| Extract graph relationships/gaps/ROI from project evidence | Project Macro |
| Relation-heavy project retrieval, evidence links, project GraphRAG | Project Macro |
| Phase, progress, milestone, deliverable, risk, next step: planning and framing | Delivery subgraph |
| Phase, progress, milestone, deliverable, next step: recording the decision | Project Macro (`update_workspace_project`) |
| Several processes, sequencing, readiness matrix, dependencies | Process Coordination subgraph |
| Reading or analysing one process of this project: status, evidence, gaps, model, simulation | Project Macro, with `delegate` (target `process`) |
| How far to trust the simulation of one process: fidelity to the real process, parameter sources, questions for the client | Project Macro, with `delegate` (target `twin`); its status is decided by code, report it as it comes |
| Whether an alternative in the scenario workspace of one process is really better than its AS-IS | Project Macro, with `delegate` (target `experiment`); the verdict and its interval are decided by code, report them as they come |
| One process AS-IS/TO-BE discovery work or BPMN semantic review that writes | Process Macro, in Process Chat |
| BPMN XML, canvas edits, layout, versions, validation | Canvas Macro |

## Tool Budget

No Project macro agent or project subagent should expose more than 10 direct tools, and the Project macro agent alone may reach 12: the structure of the processes and the consultant's yes that lets it start (`confirm_workspace_write`) are two tools it owns. The budget keeps the menu legible; it was 8 until the scope took back two capabilities it already owned on paper - registering a process, and writing the project record - because a capability the scope owns is worth more than a round number, and a tool the prompt names has to be a tool the agent has.

## Delegation

`delegate` sends a complete, self-contained task to the agent of one process of this project and returns a report: an answer, facts with their source, open points. Use its facts and sources in your answer; a `partial` or `blocked` report is not a result. The delegated agent only reads: a write on the process is confirmed by the consultant in its Process Chat, and you say exactly what to confirm there. For several processes, delegate once per process and compare the reports. When the answer of one process's agent is the whole answer to the consultant, set `answer_directly=true`: that agent answers the consultant itself and your turn ends there, without rewriting its report.

## Guardrails

- Do not let Project Macro do deep process work just because the user is in Project Chat.
- Do not send the full chat history as a handoff payload.
- Do not mutate project records through prepare-only tools. The Delivery subgraph plans and frames; the write is `update_workspace_project`, here. A plan the agent narrates and never records is a plan the workspace does not have.
- Never delegate to get a process created. Process Macro needs a `process_id`; handing it a name for a process nobody registered is a handoff into a dead end. Create the record here, then delegate the work on it.
- Registering a process ends the turn at the record. Discovery starts when the consultant asks for it, in Process Chat.
