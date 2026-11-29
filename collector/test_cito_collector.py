import unittest

from cito_collector import parse_api_response


class CitoCollectorTests(unittest.TestCase):
    def setUp(self):
        self.payload = {
            "success": True,
            "data": [
                {
                    "id": "cs2-match-101",
                    "startsAt": "2026-12-01T10:00:00.000Z",
                    "bestOf": 3,
                    "status": "upcoming",
                    "team1Id": "cs2-team-1",
                    "team2Id": "cs2-team-2",
                    "team1Name": "Team Alpha",
                    "team2Name": "Team Beta",
                    "eventId": "cs2-event-50",
                    "eventName": "Example Cup",
                    "event": {"tier": "B"},
                },
                {
                    "id": "cs2-match-102",
                    "startsAt": "2026-12-01T12:00:00.000Z",
                    "bestOf": 1,
                    "status": "upcoming",
                    "team1": {"id": "cs2-team-3", "name": "Team Gamma"},
                    "team2": {"id": "cs2-team-4", "name": "Team Delta"},
                    "event": {"id": "cs2-event-51", "name": "Another Cup", "tier": "C"},
                },
            ],
            "meta": {"total": 2, "page": 1, "hasNext": False},
        }

    def test_normalizes_fixture_fields(self):
        matches, meta = parse_api_response(self.payload)
        self.assertEqual(len(matches), 2)
        self.assertEqual(matches[0]["match_id"], "cs2-match-101")
        self.assertEqual(matches[0]["team_a"], "Team Alpha")
        self.assertEqual(matches[0]["team_b"], "Team Beta")
        self.assertEqual(matches[0]["event"], "Example Cup")
        self.assertEqual(matches[0]["best_of"], 3)
        self.assertEqual(matches[1]["team_a"], "Team Gamma")
        self.assertEqual(meta["total"], 2)

    def test_deduplicates_records(self):
        self.payload["data"].append(dict(self.payload["data"][0]))
        matches, _ = parse_api_response(self.payload)
        self.assertEqual(len(matches), 2)

    def test_rejects_unsuccessful_or_invalid_payload(self):
        with self.assertRaises(Exception):
            parse_api_response({"success": False, "error": {"code": "INVALID_KEY"}})
        with self.assertRaises(Exception):
            parse_api_response({"success": True, "data": None})


if __name__ == "__main__":
    unittest.main()
