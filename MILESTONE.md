# Milestone 1 — Typed requests and deterministic authorization

This is an original personal demonstration with fictional support records. It
uses Python's standard library only. No employer assets, real user data,
credentials, real integrations, network operations, model calls, or execution
of proposed updates are present.

## Run locally

Use Python 3.12 or newer. From the project root:

```text
python -m unittest -v
python policy_lab.py
```

The demo emits four JSON lines. Expected outcomes, in order:

| Case | Outcome | Why |
| --- | --- | --- |
| Allowed scoped read | ALLOW_READ | The trusted identity has read scope for the fictional ticket. |
| Out-of-scope read | DENY | The record is not available to that identity. |
| Proposed update held | REVIEW_REQUIRED | The typed transition passes policy, but approval is not implemented. |
| Reader cannot propose | DENY | Read permission is not permission to propose a write. |

## Design

```text
untrusted JSON -> strict request parser -> deterministic policy -> result + structured audit event
                              ^                   |
                  trusted identity fixture         +--> scoped read OR held proposal OR deny
```

An action must be known, permitted for the trusted identity, scoped to the
record, and valid for its current state. Missing and cross-team records return
the same denial. An update passing the policy gate returns a frozen proposal
for review; the program has no write executor. Record text is returned as data,
never evaluated as an instruction.

The structured audit event describes the known actor, recognized action,
outcome and reason. It contains no record summary or unvalidated action text.
This is an in-memory event returned with the result, not a durable tamper-proof
audit log. The trusted identity fixture substitutes for authentication; real
authentication, principal provisioning, persistent storage, signed approvals,
expiration and replay safeguards, concurrency handling, external connectors,
and actual AI inference are not implemented.

## Acceptance mapping

- Implemented: typed input validation; deny by default; explicit action and
  team scope; read-only synthetic retrieval; held, nonexecuting update
  proposals; structured audit events; deterministic demo and negative tests.
- Not implemented: a human-approval workflow, approval binding/replay controls,
  a write executor, a real model, deployment, or production-grade security.
- No business outcomes or production guarantees are claimed.

## Interview exercise (guided, not a memorization task)

Read this simplified decision predicate. Assume all three values are booleans:

```python
can_propose = authenticated and in_scope or permitted_action
```

1. If `authenticated=True`, `in_scope=False`, and
   `permitted_action=True`, what happens? Is that what you want?
2. Fix the expression so all three requirements must be satisfied.
3. Explain why a successful proposal still must not execute a write.

<details>
<summary>Check your reasoning</summary>

Python evaluates `and` before `or`, so a permitted action makes the original
expression true despite the out-of-scope record. Require
`authenticated and in_scope and permitted_action`. Then separately hold any
proposed change for explicitly scoped human review. A model's recommendation
is not authorization.

</details>
