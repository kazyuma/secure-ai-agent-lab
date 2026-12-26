import contextlib
import io
import json
import unittest
from dataclasses import asdict, replace

from policy_lab import Status, TICKETS
from review_lab import ReviewLab, TTL_SECONDS, main


class ReviewLabTests(unittest.TestCase):
    def setUp(self):
        self.now = 100
        self.lab = ReviewLab(lambda: self.now)

    def proposal(self, ticket="DEMO-101", actor="triager-a"):
        return self.lab.propose({"action": "propose_update", "ticket_id": ticket,
                                 "proposed_status": "triaged"}, trusted_actor_id=actor)

    def decision(self, proposal):
        return {"proposal_id": proposal.proposal_id, "fingerprint": proposal.fingerprint,
                "decision": "approve"}

    def approve(self, proposal, reviewer="reviewer-a"):
        return self.lab.approve(self.decision(proposal), trusted_reviewer_id=reviewer)

    def apply(self, approval, actor="triager-a"):
        return self.lab.apply(asdict(approval), trusted_actor_id=actor)

    def status(self):
        return self.lab.ticket_status("DEMO-101", trusted_actor_id="reader-a")

    def test_happy_path_and_fixture_preserved(self):
        proposal = self.proposal()
        self.assertIsNotNone(proposal)
        self.assertIs(self.status(), Status.NEW)
        approval = self.approve(proposal)
        self.assertIsNotNone(approval)
        self.assertIs(self.status(), Status.NEW)
        self.assertEqual(self.apply(approval).outcome, "APPLIED_SIMULATED")
        self.assertIs(self.status(), Status.TRIAGED)
        self.assertIs(TICKETS["DEMO-101"].status, Status.NEW)

    def test_proposal_scope_and_action(self):
        self.assertIsNone(self.proposal("DEMO-102"))
        self.assertIsNone(self.proposal(actor="reader-a"))
        self.assertIsNone(self.proposal(actor="unknown"))
        self.assertIsNone(self.proposal("DEMO-999"))

    def test_self_approval_denied_even_with_reviewer_role(self):
        self.assertIsNone(self.approve(self.proposal(), "triager-a"))
        self.assertEqual(self.lab.audit[-1].reason, "REVIEW_SCOPE_DENIED")
        self.assertIs(self.status(), Status.NEW)

    def test_cross_scope_unknown_and_unprivileged_reviewer(self):
        proposal = self.proposal()
        for reviewer in ("reviewer-b", "reader-a", "unknown", None):
            with self.subTest(reviewer=reviewer):
                self.assertIsNone(self.approve(proposal, reviewer))
        self.assertIs(self.status(), Status.NEW)

    def test_malformed_review_and_nonapprove(self):
        proposal = self.proposal()
        for raw in (None, [], {}, {**self.decision(proposal), "reviewer": "reviewer-a"},
                    {**self.decision(proposal), "decision": True},
                    {**self.decision(proposal), "decision": "reject"}):
            with self.subTest(raw=raw):
                self.assertIsNone(self.lab.approve(raw, trusted_reviewer_id="reviewer-a"))
        self.assertIs(self.status(), Status.NEW)

    def test_fingerprint_covers_all_proposal_fields(self):
        proposal = self.proposal()
        for field, value in (("proposal_id", "P99"), ("requester", "other"),
                             ("ticket_id", "DEMO-103"), ("team", "b"),
                             ("from_status", "resolved"), ("to_status", "resolved"),
                             ("revision", 1), ("expires_at", proposal.expires_at + 1)):
            with self.subTest(field=field):
                altered = replace(proposal, **{field: value})
                self.assertNotEqual(altered.fingerprint, proposal.fingerprint)
        self.assertEqual(proposal.fingerprint, replace(proposal).fingerprint)

    def test_altered_fingerprint_and_unknown_proposal_blocked(self):
        proposal = self.proposal()
        for raw in ({**self.decision(proposal), "fingerprint": "0" * 64},
                    {**self.decision(proposal), "proposal_id": "P999"}):
            self.assertIsNone(self.lab.approve(raw, trusted_reviewer_id="reviewer-a"))
        self.assertIs(self.status(), Status.NEW)

    def test_no_recorded_approval_means_no_transition(self):
        proposal = self.proposal()
        raw = {"proposal_id": proposal.proposal_id, "reviewer": "reviewer-a",
               "fingerprint": proposal.fingerprint}
        self.assertEqual(self.lab.apply(raw, trusted_actor_id="triager-a").outcome, "DENY")
        self.assertIs(self.status(), Status.NEW)

    def test_approval_cannot_be_altered_or_forged(self):
        approval = self.approve(self.proposal())
        for raw in ({**asdict(approval), "reviewer": "reviewer-b"},
                    {**asdict(approval), "fingerprint": "0" * 64},
                    {**asdict(approval), "proposal_id": "P999"},
                    {**asdict(approval), "approved": True}, None, []):
            with self.subTest(raw=raw):
                self.assertEqual(self.lab.apply(raw, trusted_actor_id="triager-a").outcome, "DENY")
        self.assertIs(self.status(), Status.NEW)
        self.assertEqual(self.apply(approval).outcome, "APPLIED_SIMULATED")

    def test_only_originating_requester_can_consume(self):
        approval = self.approve(self.proposal())
        for actor in ("reviewer-a", "reader-a", "triager-b", "unknown", None):
            self.assertEqual(self.apply(approval, actor).outcome, "DENY")
        self.assertIs(self.status(), Status.NEW)

    def test_expiration_before_approval_inclusive_boundary(self):
        proposal = self.proposal()
        self.now += TTL_SECONDS
        self.assertIsNone(self.approve(proposal))
        self.assertEqual(self.lab.audit[-1].reason, "EXPIRED")

    def test_expiration_between_approval_and_apply(self):
        approval = self.approve(self.proposal())
        self.now += TTL_SECONDS
        self.assertEqual(self.apply(approval).reason, "EXPIRED")
        self.assertIs(self.status(), Status.NEW)

    def test_stale_parallel_proposal_denied_on_approval(self):
        first, second = self.proposal(), self.proposal()
        self.apply(self.approve(first))
        self.assertIsNone(self.approve(second))
        self.assertEqual(self.lab.audit[-1].reason, "STALE_OR_POLICY_CHANGED")

    def test_stale_parallel_approval_denied_on_apply(self):
        first, second = self.approve(self.proposal()), self.approve(self.proposal())
        self.assertEqual(self.apply(first).outcome, "APPLIED_SIMULATED")
        self.assertEqual(self.apply(second).reason, "STALE_OR_POLICY_CHANGED")
        self.assertIs(self.status(), Status.TRIAGED)

    def test_repeated_approval_and_replay_have_no_second_effect(self):
        proposal = self.proposal()
        approval = self.approve(proposal)
        self.assertIsNone(self.approve(proposal))
        self.assertEqual(self.lab.audit[-1].reason, "ALREADY_APPROVED")
        self.assertEqual(self.apply(approval).outcome, "APPLIED_SIMULATED")
        self.assertEqual(self.apply(approval).reason, "ALREADY_CONSUMED")
        self.assertEqual(sum(e.outcome == "APPLIED_SIMULATED" for e in self.lab.audit), 1)

    def test_audit_has_no_record_payload_or_unknown_fields(self):
        self.proposal("DEMO-103")
        self.lab.approve({"junk": "demo text"}, trusted_reviewer_id="unknown-value")
        audit = str(self.lab.audit)
        self.assertNotIn(TICKETS["DEMO-103"].summary, audit)
        self.assertNotIn("DEMO-103", audit)
        self.assertNotIn("demo text", audit)
        self.assertNotIn("unknown-value", audit)

    def test_cli_contract(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            main()
        events = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual([e["outcome"] for e in events],
                         ["REVIEW_REQUIRED", "APPROVED", "APPLIED_SIMULATED", "DENY"])
        self.assertEqual(events[-1]["reason"], "ALREADY_CONSUMED")


if __name__ == "__main__":
    unittest.main()
