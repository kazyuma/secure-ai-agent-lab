"""In-memory review and approval simulation using fictional support tickets.

Identity and clock are trusted *fixtures*, not caller-provided model input.
This is a single-process demonstration, not an authorization service.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, replace
from types import MappingProxyType
from typing import Callable

from policy_lab import Action, PRINCIPALS, Status, TICKETS, parse_request

# A dual-role identity tests separation of duties, not self-approval permission.
REVIEWERS = MappingProxyType({"reviewer-a": "a", "reviewer-b": "b", "triager-a": "a"})
TTL_SECONDS = 60


@dataclass(frozen=True)
class ProposalReceipt:
    proposal_id: str
    requester: str
    ticket_id: str
    team: str
    from_status: str
    to_status: str
    revision: int
    expires_at: int

    @property
    def fingerprint(self) -> str:
        canonical = json.dumps(asdict(self), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class ApprovalReceipt:
    proposal_id: str
    fingerprint: str
    reviewer: str


@dataclass(frozen=True)
class Event:
    actor: str
    operation: str
    outcome: str
    reason: str


class ReviewLab:
    def __init__(self, clock: Callable[[], int]):
        self._clock = clock
        self._tickets = dict(TICKETS)
        self._revisions = dict.fromkeys(TICKETS, 0)
        self._proposals: dict[str, ProposalReceipt] = {}
        self._approvals: dict[str, ApprovalReceipt] = {}
        self._consumed: set[str] = set()
        self._events: list[Event] = []
        self._next = 1

    @property
    def audit(self) -> tuple[Event, ...]:
        return tuple(self._events)

    def _record(self, actor: str, operation: str, outcome: str, reason: str) -> Event:
        actor = actor if type(actor) is str and (actor in PRINCIPALS or actor in REVIEWERS) else "unknown"
        event = Event(actor, operation, outcome, reason)
        self._events.append(event)
        return event

    def ticket_status(self, ticket_id: str, *, trusted_actor_id: str) -> Status | None:
        principal = PRINCIPALS.get(trusted_actor_id) if type(trusted_actor_id) is str else None
        ticket = self._tickets.get(ticket_id) if type(ticket_id) is str else None
        if principal and Action.READ in principal.actions and ticket and ticket.team == principal.team:
            self._record(trusted_actor_id, "read_status", "ALLOW_READ", "SCOPED_READ")
            return ticket.status
        self._record(trusted_actor_id, "read_status", "DENY", "RECORD_NOT_AVAILABLE")
        return None

    def propose(self, raw: object, *, trusted_actor_id: str) -> ProposalReceipt | None:
        principal = PRINCIPALS.get(trusted_actor_id) if type(trusted_actor_id) is str else None
        try:
            request = parse_request(raw)
        except (ValueError, TypeError):
            self._record(trusted_actor_id, "propose", "DENY", "MALFORMED_REQUEST")
            return None
        ticket = self._tickets.get(request.ticket_id)
        if (not principal or Action.PROPOSE_UPDATE not in principal.actions
                or request.action is not Action.PROPOSE_UPDATE or not ticket
                or principal.team != ticket.team or ticket.status is not Status.NEW
                or request.proposed_status is not Status.TRIAGED):
            self._record(trusted_actor_id, "propose", "DENY", "POLICY_DENIED")
            return None
        receipt = ProposalReceipt(f"P{self._next}", trusted_actor_id, ticket.ticket_id,
                                  ticket.team, ticket.status.value, Status.TRIAGED.value,
                                  self._revisions[ticket.ticket_id], self._clock() + TTL_SECONDS)
        self._next += 1
        self._proposals[receipt.proposal_id] = receipt
        self._record(trusted_actor_id, "propose", "REVIEW_REQUIRED", "HELD")
        return receipt

    def _current_problem(self, proposal: ProposalReceipt) -> str | None:
        if proposal.proposal_id in self._consumed:
            return "ALREADY_CONSUMED"
        if self._clock() >= proposal.expires_at:
            return "EXPIRED"
        ticket = self._tickets.get(proposal.ticket_id)
        principal = PRINCIPALS.get(proposal.requester)
        if (not principal or not ticket or
                Action.PROPOSE_UPDATE not in principal.actions
                or principal.team != proposal.team or ticket.team != proposal.team
                or ticket.status.value != proposal.from_status
                or self._revisions[ticket.ticket_id] != proposal.revision
                or proposal.from_status != Status.NEW.value
                or proposal.to_status != Status.TRIAGED.value):
            return "STALE_OR_POLICY_CHANGED"
        return None

    @staticmethod
    def _valid_fields(raw: object, fields: set[str]) -> bool:
        return (type(raw) is dict and set(raw) == fields
                and all(type(value) is str for value in raw.values()))

    def approve(self, raw: object, *, trusted_reviewer_id: str) -> ApprovalReceipt | None:
        """Explicit simulated review of exactly the displayed proposal fingerprint."""
        def deny(reason: str) -> None:
            self._record(trusted_reviewer_id, "approve", "DENY", reason)

        if not self._valid_fields(raw, {"proposal_id", "fingerprint", "decision"}):
            return deny("MALFORMED_APPROVAL")
        if raw["decision"] != "approve":
            return deny("NOT_APPROVED")
        proposal = self._proposals.get(raw["proposal_id"])
        reviewer_team = REVIEWERS.get(trusted_reviewer_id) if type(trusted_reviewer_id) is str else None
        if (not proposal or not reviewer_team or reviewer_team != proposal.team
                or trusted_reviewer_id == proposal.requester):
            return deny("REVIEW_SCOPE_DENIED")
        if raw["fingerprint"] != proposal.fingerprint:
            return deny("PROPOSAL_MISMATCH")
        if problem := self._current_problem(proposal):
            return deny(problem)
        if proposal.proposal_id in self._approvals:
            return deny("ALREADY_APPROVED")
        approval = ApprovalReceipt(proposal.proposal_id, proposal.fingerprint, trusted_reviewer_id)
        self._approvals[proposal.proposal_id] = approval
        self._record(trusted_reviewer_id, "approve", "APPROVED", "EXACT_PROPOSAL")
        return approval

    def apply(self, raw: object, *, trusted_actor_id: str) -> Event:
        """Only the originating requester can consume a matching recorded approval."""
        def deny(reason: str) -> Event:
            return self._record(trusted_actor_id, "apply", "DENY", reason)

        if not self._valid_fields(raw, {"proposal_id", "fingerprint", "reviewer"}):
            return deny("MALFORMED_APPROVAL")
        proposal = self._proposals.get(raw["proposal_id"])
        approved = self._approvals.get(raw["proposal_id"])
        if (not proposal or type(trusted_actor_id) is not str
                or trusted_actor_id != proposal.requester or not approved):
            return deny("APPROVAL_NOT_AVAILABLE")
        if asdict(approved) != raw or approved.fingerprint != proposal.fingerprint:
            return deny("APPROVAL_MISMATCH")
        if (approved.reviewer == proposal.requester
                or REVIEWERS.get(approved.reviewer) != proposal.team):
            return deny("REVIEW_SCOPE_DENIED")
        if problem := self._current_problem(proposal):
            return deny(problem)
        self._tickets[proposal.ticket_id] = replace(
            self._tickets[proposal.ticket_id], status=Status(proposal.to_status))
        self._revisions[proposal.ticket_id] += 1
        self._consumed.add(proposal.proposal_id)
        return self._record(trusted_actor_id, "apply", "APPLIED_SIMULATED", "ONE_TIME_TRANSITION")


def main() -> None:
    lab = ReviewLab(lambda: 100)
    proposal = lab.propose({"action": "propose_update", "ticket_id": "DEMO-101",
                            "proposed_status": "triaged"}, trusted_actor_id="triager-a")
    assert proposal is not None
    decision = {"proposal_id": proposal.proposal_id, "fingerprint": proposal.fingerprint,
                "decision": "approve"}
    approval = lab.approve(decision, trusted_reviewer_id="reviewer-a")
    assert approval is not None
    lab.apply(asdict(approval), trusted_actor_id="triager-a")
    lab.apply(asdict(approval), trusted_actor_id="triager-a")
    for event in lab.audit:
        print(json.dumps(asdict(event), sort_keys=True))


if __name__ == "__main__":
    main()
