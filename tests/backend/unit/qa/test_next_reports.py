import hashlib
from io import BytesIO
import json
import unittest
from zipfile import ZipFile

from dev_agent.engines.qa.next.reports import evidence_zip, pdf_report


class ReportTests(unittest.TestCase):
    def test_repair_trace_in_both_exports(self):
        run = {
            "generation_id": "b0714471-d7fc-40fd-8fde-b35495a9690c",
            "document_id": "21d93f62-8509-4175-9aa3-944931bb8aa1",
            "repairs": 1,
            "result_generation_id": "b0714471-d7fc-40fd-8fde-b35495a9690a",
            "execution_failure_id": "b0714471-d7fc-40fd-8fde-b35495a9690b",
            "steps": [
                {"id": "s1", "build": "a" * 64, "repeat": False},
                {"id": "s1", "build": "a" * 64, "repeat": True},
                {"id": "s1", "build": "b" * 64, "repeat": False},
            ],
        }
        with ZipFile(BytesIO(evidence_zip(run, {}))) as archive:
            report = json.loads(archive.read("report.json"))
            for key in ("generation_id", "document_id", "repairs", "result_generation_id", "execution_failure_id"):
                self.assertEqual(report[key], run[key])
            for step, exported in zip(run["steps"], report["steps"], strict=True):
                self.assertEqual(exported["build"], step["build"])
                self.assertIs(exported["repeat"], step["repeat"])
            pdf = archive.read("report.pdf")
            for label in ("재현 검사", "코드 수정", "승인 문서 ID", "최초 생성본 ID", "결과 생성본 ID", "실행 실패 ID", "빌드"):
                self.assertIn(label.encode("utf-16-be").hex().encode(), pdf)

    def test_pdf_pages_and_offsets(self):
        run = {"project": "업무", "steps": [{"actual": "긴 문장" * 600}]}
        pdf = pdf_report(run)
        self.assertTrue(pdf.startswith(b"%PDF-1.4"))
        self.assertIn("업무".encode("utf-16-be").hex().encode(), pdf)
        self.assertGreater(pdf.count(b"/Type /Page "), 1)
        start = int(pdf.split(b"startxref\n")[1].splitlines()[0])
        table = pdf[start:].splitlines()
        self.assertEqual(table[0], b"xref")
        count = int(table[1].split()[1])
        for n, line in enumerate(table[3:count + 2], 1):
            self.assertTrue(pdf[int(line[:10]):].startswith(f"{n} 0 obj\n".encode()))

    def test_export_scope_and_checksums(self):
        png = b"\x89PNG\r\n\x1a\n"
        images = {"1.png": png, "2.png": b"other", "unused.png": png, "../bad.png": png}
        run = {"status": "held", "steps": [
            {"image": "1.png", "expected": "성공", "actual": "실패"},
            {"image": "1.png"}, {"image": "2.png"}, {"image": "../bad.png"},
            {"image": "3.png"},
        ]}
        with ZipFile(BytesIO(evidence_zip(run, images))) as archive:
            self.assertCountEqual(archive.namelist(), [
                "images/1.png", "report.pdf", "report.json", "SHA256SUMS",
            ])
            report = json.loads(archive.read("report.json"))
            self.assertEqual(report["missing_images"], ["2.png", "3.png"])
            self.assertEqual(report["status"], "held")
            self.assertEqual(report["steps"][0]["actual"], "실패")
            self.assertEqual(archive.read("report.pdf"), pdf_report(run))
            lines = archive.read("SHA256SUMS").decode().splitlines()
            self.assertEqual(len(lines), 3)
            for line in lines:
                digest, path = line.split("  ")
                self.assertEqual(hashlib.sha256(archive.read(path)).hexdigest(), digest)

    def test_private_fields_never_enter_report(self):
        run = {"trace": "leak", "reason": "Authorization: Bearer leak",
               "generation_id": "leak", "document_id": "leak", "repairs": "leak", "steps": [
            {"build": "leak", "repeat": "leak", "actual": "<script>leak</script>"},
            {"actual": "password=leak", "action": "비밀번호 입력 leak", "source": "leak"},
        ]}
        with ZipFile(BytesIO(evidence_zip(run, {}))) as archive:
            self.assertNotIn(b"leak", archive.read("report.json"))
            self.assertNotIn("leak".encode("utf-16-be").hex().encode(), archive.read("report.pdf"))
