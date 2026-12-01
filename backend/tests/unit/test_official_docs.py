import json
import unittest
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from dev_agent.features import official_docs


class OfficialDocumentsTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "docs.json"
        self.snapshot = {
            "api_version": "v2", "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "documents": [{"indicator": "A.B", "title": "전력 소비량 (단위)"},
                          {"indicator": "C.D", "title": "철도 화물량"}],
        }

    def test_search_selects_document_or_returns_empty(self):
        for query, expected in [("소비량을 표시", ["A.B"]), ("화물량과 소비량", ["A.B", "C.D"]),
                                ("c.d", ["C.D"]), ("강수 예보", []), ("", [])]:
            with self.subTest(query=query):
                result = official_docs.search(self.snapshot, query)
                self.assertEqual([doc["indicator"] for doc in result["documents"]], expected)
                self.assertEqual(result["retrieved_at"], self.snapshot["retrieved_at"])

    def test_fresh_snapshot_works_offline(self):
        self.path.write_text(json.dumps(self.snapshot), encoding="utf-8")
        with patch.object(official_docs, "collect", side_effect=AssertionError):
            self.assertEqual(official_docs.load_for_search(self.path), self.snapshot)

    def test_handoff_preserves_document_and_maps_each_requirement(self):
        document = {"document_id": "example", "version": 3, "content": {
            "out_of_scope": ["철도 화물량"], "requirements": [
                {"id": "REQ-002", "title": "월별 소비량", "description": "표로 표시한다"},
                {"id": "REQ-003", "title": "메모", "description": "저장한다"},
            ]}}
        before = json.dumps(document)
        output = official_docs.handoff(self.snapshot, document)
        self.assertEqual(output["document_id"], document["document_id"])
        self.assertEqual(output["version"], 3)
        first, second = output["references"]
        self.assertEqual([first["requirement_id"], second["requirement_id"]], ["REQ-002", "REQ-003"])
        self.assertEqual(first["documents"], [self.snapshot["documents"][0]])
        self.assertEqual(second["documents"], [])
        self.assertEqual(json.dumps(document), before)

    def test_example_for_wrong_indicator_is_rejected(self):
        metadata = {"id": "A.B", "source": {"id": "2"}, "name": "전력 소비량"}
        example = {"indicator": {"id": "C.D"}}
        with patch.object(official_docs, "read_rows", side_effect=[metadata, example]):
            with self.assertRaisesRegex(ValueError, "Inconsistent"):
                official_docs.collect("A.B")

    def test_expired_snapshot_replaced_only_after_full_refresh(self):
        self.snapshot["retrieved_at"] = "2000-01-01T00:00:00+00:00"
        original = json.dumps(self.snapshot)
        self.path.write_text(original, encoding="utf-8")
        with patch.object(official_docs, "collect", side_effect=[{}, OSError("unavailable")]):
            with self.assertRaises(OSError):
                official_docs.load_for_search(self.path)
        self.assertEqual(self.path.read_text(encoding="utf-8"), original)
        with patch.object(official_docs, "collect", side_effect=self.snapshot["documents"]):
            updated = official_docs.load_for_search(self.path)
        self.assertEqual(updated, json.loads(self.path.read_text(encoding="utf-8")))
        self.assertNotEqual(updated["retrieved_at"], self.snapshot["retrieved_at"])
