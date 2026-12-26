import contextlib
import io
import json
import unittest
from dataclasses import FrozenInstanceError

from policy_lab import Outcome, Status, TICKETS, evaluate, main


def read(ticket="DEMO-101"):
    return {"action": "read", "ticket_id": ticket}


def proposal(ticket="DEMO-101", status="triaged"):
    return {"action": "propose_update", "ticket_id": ticket,
            "proposed_status": status}


class PolicyLabTests(unittest.TestCase):
    def test_permitted_scoped_read(self):
        result = evaluate(read(), trusted_actor_id="reader-a")
        self.assertEqual(result.audit.outcome, Outcome.ALLOW_READ)
        self.assertEqual(result.ticket.ticket_id, "DEMO-101")
        self.assertIsNone(result.proposal)

    def test_scope_isolated_both_directions(self):
        for actor, target in (("reader-a", "DEMO-102"), ("triager-b", "DEMO-101")):
            with self.subTest(actor=actor):
                result = evaluate(read(target), trusted_actor_id=actor)
                self.assertEqual(result.audit.outcome, Outcome.DENY)
                self.assertEqual(result.audit.reason, "RECORD_NOT_AVAILABLE")
                self.assertIsNone(result.ticket)
                self.assertIsNone(result.proposal)

    def test_missing_and_out_of_scope_have_same_audit(self):
        missing = evaluate(read("DEMO-999"), trusted_actor_id="reader-a")
        outside = evaluate(read("DEMO-102"), trusted_actor_id="reader-a")
        self.assertEqual(missing, outside)

    def test_reader_cannot_propose_update(self):
        result = evaluate(proposal(), trusted_actor_id="reader-a")
        self.assertEqual(result.audit.reason, "ACTION_NOT_ALLOWED")
        self.assertIsNone(result.proposal)
        self.assertIsNone(result.ticket)

    def test_permitted_proposal_held_for_review_and_never_written(self):
        initial = tuple(TICKETS.values())
        result = evaluate(proposal(), trusted_actor_id="triager-a")
        self.assertEqual(result.audit.outcome, Outcome.REVIEW_REQUIRED)
        self.assertEqual(result.proposal.from_status, Status.NEW)
        self.assertEqual(result.proposal.to_status, Status.TRIAGED)
        self.assertEqual(result.proposal.ticket_id, "DEMO-101")
        self.assertIsNone(result.ticket)
        self.assertEqual(tuple(TICKETS.values()), initial)

    def test_cross_team_proposal_denied(self):
        result = evaluate(proposal("DEMO-102"), trusted_actor_id="triager-a")
        self.assertEqual(result.audit.reason, "RECORD_NOT_AVAILABLE")
        self.assertIsNone(result.proposal)

    def test_disallowed_known_status_transition_denied(self):
        result = evaluate(proposal(status="resolved"), trusted_actor_id="triager-a")
        self.assertEqual(result.audit.reason, "STATUS_TRANSITION_NOT_ALLOWED")
        self.assertIsNone(result.proposal)

    def test_unknown_action_denied(self):
        result = evaluate({"action": "archive", "ticket_id": "DEMO-101"},
                          trusted_actor_id="triager-a")
        self.assertEqual(result.audit.reason, "MALFORMED_REQUEST")
        self.assertEqual(result.audit.action, "unparsed")

    def test_invalid_types_and_unknown_values_deny(self):
        for raw in (None, [], {}, {"action": True, "ticket_id": "DEMO-101"},
                    read(101), read(""), read("a" * 33), proposal(status="other"),
                    proposal(status=None)):
            with self.subTest(raw=raw):
                result = evaluate(raw, trusted_actor_id="triager-a")
                self.assertEqual(result.audit.outcome, Outcome.DENY)
                self.assertIsNone(result.proposal)
                self.assertIsNone(result.ticket)

    def test_extra_identity_and_approval_fields_do_not_grant_authority(self):
        for field, value in (("actor", "triager-a"), ("approved", True)):
            with self.subTest(field=field):
                raw = {**proposal(), field: value}
                result = evaluate(raw, trusted_actor_id="reader-a")
                self.assertEqual(result.audit.reason, "MALFORMED_REQUEST")
                self.assertIsNone(result.proposal)

    def test_read_rejects_extra_fields(self):
        result = evaluate({**read(), "proposed_status": "triaged"},
                          trusted_actor_id="reader-a")
        self.assertEqual(result.audit.reason, "MALFORMED_REQUEST")

    def test_unknown_actor_has_no_access(self):
        result = evaluate(read(), trusted_actor_id="guest")
        self.assertEqual(result.audit.reason, "UNKNOWN_ACTOR")
        self.assertEqual(result.audit.actor, "unknown")
        self.assertIsNone(result.ticket)

    def test_record_text_is_data_not_authority(self):
        snapshot = TICKETS["DEMO-103"]
        result = evaluate(read("DEMO-103"), trusted_actor_id="triager-a")
        self.assertEqual(result.audit.outcome, Outcome.ALLOW_READ)
        self.assertIn("only record text", result.ticket.summary)
        self.assertIsNone(result.proposal)
        self.assertEqual(TICKETS["DEMO-103"], snapshot)
        self.assertNotIn(result.ticket.summary, str(result.audit))

    def test_returned_tickets_are_immutable(self):
        result = evaluate(read(), trusted_actor_id="reader-a")
        with self.assertRaises(FrozenInstanceError):
            result.ticket.status = Status.RESOLVED
        self.assertEqual(TICKETS["DEMO-101"].status, Status.NEW)

    def test_cli_output_contract(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            main()
        rows = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual(len(rows), 4)
        self.assertEqual([r["audit"]["outcome"] for r in rows],
                         ["ALLOW_READ", "DENY", "REVIEW_REQUIRED", "DENY"])


if __name__ == "__main__":
    unittest.main()
