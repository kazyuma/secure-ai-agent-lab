# Milestone 2 — Exact-proposal review and one-time simulated transition

An original, clean-room personal learning lab using fictional support tickets.
No third-party or employer records, real systems, network access, model calls,
credentials, command execution, or external updates are involved.
The original Milestone 1 files are unchanged and remain runnable.

## Reproduce

Python 3.12 or newer; no packages to install:

```text
python -m unittest -v
python policy_lab.py
python review_lab.py
```

Expected Milestone 2 demo:

| Step | Outcome | Meaning |
| --- | --- | --- |
| Request a status change | REVIEW_REQUIRED | Policy permits proposing, not changing. |
| Separate scoped reviewer approves | APPROVED | Exact stored proposal is bound to a reviewer. |
| Originating requester consumes approval | APPLIED_SIMULATED | One fictional record changes in memory. |
| Repeat the same request | DENY | The original approval was already consumed. |

## Design and trust boundaries

```text
untrusted typed request -> scope + state policy -> frozen proposal
                                                       |
                               trusted reviewer + exact fingerprint
                                                       |
                                                    approval
                                                       |
                           requester + recorded approval comparison
                                                       |
                          expiry + policy + state revision recheck
                                                       |
                         in-memory transition once; metadata-only audit
```

The proposal binds the requester, ticket identifier, team, allowed transition,
revision, expiry and unique proposal identifier within one running instance.
The SHA-256 digest is computed over canonical sorted JSON. The reviewer
explicitly supplies the matching digest and decision; its identity comes from
the test fixture rather than the decision payload. The simulated approval is
saved server-side and only the originating requester may consume it.
The digest is a comparison value, not a signature, credential, or proof of
identity. Passing a matching digest alone is insufficient without a recorded
approval.

A reviewer cannot self-approve, even if the same fixture identity has both
roles. Out-of-team, unrecognized, malformed, stale, changed and replayed
requests are denied. The expiry check is inclusive at the deadline. A second
proposal or approval for the same state revision becomes stale after a
successful transition; the original fixture stays immutable. Audit events
contain known actor, recognized operation, outcome and reason, not ticket
text, identifier, approval payload or unvalidated input. An injected clock
supports deterministic boundary tests.

## Evidence and limits

Tested in an isolated Python 3.12.16 process: 32 unit tests passed (15 baseline
and 17 review tests). Both CLI programs completed as designed. This implements
only an in-memory, single-process model. Restarting discards all review and
state history; it is not resilient to parallel threads, crashes or multiple
instances. Authorization is demonstrated with static trusted identities and
clock fixtures, not real authentication. No interactive review UI, durable
audit store, signatures, external write capability, model integration,
production security or business impact is claimed. A real implementation
would require authenticated reviewer sessions, trusted time, persistent
unique IDs, transactional consume-and-update, tamper-resistant audit and
revocation handling. This demonstration deliberately stops before those steps.

## Guided read-and-fix exercise

Suppose a reviewer approves a proposal to move a fictional ticket from NEW to
TRIAGED. Before that approval is used, a different approved proposal already
moves the ticket to TRIAGED.

1. Read `_current_problem` and identify the checks that stop the second change.
2. Explain why checking only the digest would be insufficient.
3. Imagine removing the revision/status check. Which test demonstrates the
   missing safeguard in the actual code?

<details>
<summary>Answer</summary>

The current record's status and revision must still match the proposal.
The digest proves only that the proposal has the same content; it doesn't
prove the record is unchanged. The two stale-parallel-proposal tests protect
this behavior, including the case where both proposals were approved before
either applied. In a real service, the check and change must be atomic so
two workers cannot pass the recheck at the same time.

</details>
