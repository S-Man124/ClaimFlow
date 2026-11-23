import unittest

from app.packet import build_packet


class PacketReviewFlagTests(unittest.TestCase):

    def test_open_finding_preserves_original_escalation_flag(self):
        claims = {
            "C05": {
                "participant_id": "P-1005",
                "lines": [{
                    "line_id": "C05-L1",
                    "category": "Materials",
                    "claimed": 900.00,
                    "receipt_total": 800.00,
                    "expense_date": "2026-09-15",
                    "receipt_date": "2026-09-15",
                    "document_file": "C05_receipt.pdf",
                }],
            }
        }

        findings = [{
            "claim_id": "C05",
            "line_id": "C05-L1",
            "rule_id": "R2",
            "error_type": "amount_mismatch",
            "document_file": "C05_receipt.pdf",
            "needs_human_review": False,
            "state": "open",
        }]

        packet = build_packet(
            claim_id="C05",
            claims=claims,
            findings=findings,
            security=[],
            audit=[],
        )

        self.assertEqual(len(packet["unresolved_findings"]), 1)
        self.assertFalse(
            packet["findings"][0]["needs_human_review"]
        )
        self.assertEqual(packet["status"], "needs_correction")


if __name__ == "__main__":
    unittest.main()
