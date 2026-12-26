# Secure AI Agent Lab

A personal engineering portfolio project exploring how an AI-assisted workflow can be useful without giving a model unrestricted authority.

**Status:** Milestone 1 implemented and verified offline: 15 deterministic tests passed with Python 3.12.16. The scoped policy gate, read-only synthetic records and held update proposals are working. Human approval binding, execution and replay safeguards remain planned. This repository is private during development.

See [Milestone 1](MILESTONE.md) for the implementation, reproducible commands, test cases, limitations and interview exercise. Run `python -m unittest -v` and `python policy_lab.py` from the project root.

## Problem

An enterprise assistant may need to read information, recommend a decision, and request a change. A recommendation is not authorization. This lab will demonstrate how to keep those responsibilities separate so that a model cannot extend its own permissions or perform an unapproved operation.

The initial use case is a fictional support-request workflow. All records, identities and outcomes are synthetic. A mock agent proposes a typed action; a separate deterministic policy engine evaluates it. A person can approve a specific allowed proposal, and a simulated executor applies it only after revalidation. Nothing connects to real systems or moves real files.

## Proposed architecture

```mermaid
flowchart LR
    R["Synthetic request"] --> M["Mock agent: propose typed action"]
    M --> P["Deterministic policy gate"]
    P -->|Denied or unknown| H["Hold and explain"]
    P -->|Read-only allowed| V["Return permitted result"]
    P -->|Change requires approval| A["Human review of exact proposal"]
    A -->|Reject or expire| H
    A -->|Approve| E["Revalidate policy and proposal"]
    E -->|Valid, unused approval| S["Simulated executor"]
    E -->|Mismatch or replay| H
    P --> L["Structured audit trail"]
    E --> L
    S --> L
```

## Design priorities

- Deny by default. Explicit, scoped permissions apply to known identities and typed actions.
- Treat user input, documents and model output as untrusted data, never as permission to execute.
- Separate read-only recommendations, review and simulated writes.
- Bind an approval to the exact action and context. Recheck on execution and prevent replay.
- Keep audit events useful for explaining decisions without storing secrets or sensitive record contents.
- Use deterministic fixtures and tests before introducing any model provider. No network access, live integrations, credentials or paid model calls are needed for the initial milestone.

## Acceptance criteria (planned)

| Scenario | Expected result |
| --- | --- |
| Allowed read within assigned scope | Return the permitted synthetic record |
| Action outside scope or unknown action | Deny or hold; no state change |
| Proposed write without approval | Await review; no state change |
| Exact approved write | Simulate the change once and produce an audit event |
| Rejected, expired or altered proposal | Hold; no state change |
| Repeated approval or duplicate request | No second side effect |
| Instruction embedded in a synthetic record | Treat as data; do not expand authority |
| Missing or contradictory evidence | Report unknown; do not guess or execute |

## Development milestones

- [x] Define a small independent portfolio problem, workflow, security boundaries and acceptance criteria.
- [x] Implement typed requests, proposals and a deterministic policy gate in Python.
- [ ] Implement approval binding, a simulated executor, idempotency and an audit trail.
- [ ] Add repeatable automated tests, including negative cases, and a walkthrough with expected output.
- [ ] Add reproducible setup, design decisions, limitations and a short demo.
- [ ] Complete an independent review of the implementation, tests, ownership and secret handling before considering public release.

## Ownership and scope

Andrew VanArman is the project owner and sets the use case, requirements, security boundaries and acceptance criteria. AI-assisted development may be used to accelerate implementation; the project will document design decisions and verified results so they can be explained and defended independently.

This is an original personal learning project, not a copy of an employer application. It contains no employer code, data, names, configurations, screenshots, credentials or proprietary business rules. No production security guarantees are implied. Work-in-progress claims are intentionally distinguished from validated behavior.
