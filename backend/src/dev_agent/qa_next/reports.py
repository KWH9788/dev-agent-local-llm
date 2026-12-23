"""Read-only exports. Korean PDF display needs a viewer with Adobe Korea1 fonts.

PNG bytes come from the trusted capture worker, which must mask private content
before capture. No paths or external URLs are opened by the exporter.
"""

from hashlib import sha256
from io import BytesIO
import json
import re
from zipfile import ZIP_DEFLATED, ZipFile


_SENSITIVE = re.compile(
    r"authorization|\bbearer\s+|\bcookie\b|password|passwd|비밀번호|암호|"
    r"api[-_ ]?key|secret|token|https?://[^/\s]+@|-----BEGIN .*PRIVATE KEY|</?[a-z][^>]*>",
    re.IGNORECASE,
)
_PNG_NAME = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,120}\.png")
_UUID = re.compile(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")


def _text(value):
    if value is None:
        return ""
    if not isinstance(value, (str, int, float)):
        return "[비공개]"
    text = str(value)
    return "[비공개]" if _SENSITIVE.search(text) else text


def _public(run):
    summary = {
        k: _text(run.get(k))
        for k in (
            "id",
            "project",
            "version",
            "created_at",
            "status",
            "reason",
        )
    }
    for field in ("generation_id", "document_id", "result_generation_id", "preflight_id", "execution_failure_id"):
        value = _text(run.get(field))
        summary[field] = value if _UUID.fullmatch(value) else ""
    repairs = run.get("repairs")
    summary["repairs"] = repairs if type(repairs) is int and repairs >= 0 else None
    summary["steps"] = []
    for step in run["steps"]:
        visible = {
            k: _text(step.get(k))
            for k in (
                "id",
                "requirement",
                "engine",
                "action",
                "expected",
                "actual",
                "status",
                "at",
            )
        }
        image = _text(step.get("image"))
        visible["image"] = image if _PNG_NAME.fullmatch(image) else ""
        build = _text(step.get("build"))
        visible["build"] = build if re.fullmatch(r"[0-9a-fA-F]{64}", build) else ""
        repeat = step.get("repeat")
        visible["repeat"] = repeat if isinstance(repeat, bool) else None
        summary["steps"].append(visible)
    return summary


def _lines(report):
    yield 15, "QA 검증 보고서"
    yield 11, f"프로젝트   {report['project']}    승인 문서 버전   {report['version']}"
    if report["document_id"]:
        yield 10, "승인 문서 ID   " + report["document_id"]
    if report["generation_id"]:
        yield 10, "최초 생성본 ID   " + report["generation_id"]
    for field, label in (("result_generation_id", "결과 생성본 ID"), ("preflight_id", "사전 실행 ID"),
                         ("execution_failure_id", "실행 실패 ID")):
        if report[field]:
            yield 10, label + "   " + report[field]
    if report["repairs"] is not None:
        yield 10, f"코드 수정   {report['repairs']}회"
    yield 10, f"실행 ID   {report['id']}    생성 시각   {report['created_at']}"
    yield 11, f"판정   {report['status']}    기록된 단계   {len(report['steps'])}"
    if report["reason"]:
        yield 10, "사유   " + report["reason"]
    for n, step in enumerate(report["steps"], 1):
        yield 12, f"{n}.  {step['engine']}   {step['status']}   {step['id']}"
        if step["repeat"] is not None:
            yield 10, "재현 검사" if step["repeat"] else "기본 검사"
        for key, label in (
            ("build", "빌드"),
            ("requirement", "요구사항"),
            ("action", "실행"),
            ("expected", "기대 결과"),
            ("actual", "관찰 결과"),
            ("at", "시각"),
            ("image", "화면 참조"),
        ):
            if step[key]:
                yield 10, label + "   " + step[key]


def _draw(x, y, size, text):
    # PDF operands never contain raw user strings. UniKS-UCS2-H is BMP only.
    text = "".join(c if 32 <= ord(c) <= 0xFFFF else "?" for c in text)
    encoded = text.encode("utf-16-be", "replace").hex()
    return f"BT /F1 {size} Tf {x} {y} Td <{encoded}> Tj ET\n".encode()


def _pages(report):
    page, y = bytearray(), 790
    for size, text in _lines(report):
        width = 492 // size
        for line in text.splitlines():
            for i in range(0, len(line), width):
                if y < 60:
                    yield bytes(page)
                    page, y = bytearray(), 790
                if size >= 12:
                    page.extend(b"0.07 0.29 0.37 rg\n")
                else:
                    page.extend(b"0.1 0.15 0.22 rg\n")
                page.extend(_draw(48, y, size, line[i : i + width]))
                y -= size + 6
        y -= 4
    yield bytes(page)


def pdf_report(run: dict) -> bytes:
    """Generate a text PDF using a predefined Korean CID font and A4 pages."""
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"",  # Filled once the number of pages is known.
        b"<< /Type /Font /Subtype /Type0 /BaseFont /HYSMyeongJo-Medium-UniKS-UCS2-H "
        b"/Encoding /UniKS-UCS2-H /DescendantFonts [4 0 R] >>",
        b"<< /Type /Font /Subtype /CIDFontType0 /BaseFont /HYSMyeongJo-Medium "
        b"/CIDSystemInfo << /Registry (Adobe) /Ordering (Korea1) /Supplement 1 >> "
        b"/DW 1000 /W [1 95 600] /FontDescriptor 5 0 R >>",
        b"<< /Type /FontDescriptor /FontName /HYSMyeongJo-Medium /Flags 6 "
        b"/FontBBox [0 -148 1001 880] /ItalicAngle 0 /Ascent 880 /Descent -120 "
        b"/CapHeight 680 /StemV 78 >>",
    ]
    kids = []
    for n, page in enumerate(_pages(_public(run)), 1):
        page += _draw(48, 30, 9, f"QA   /   {n}")
        ref = len(objects) + 1
        kids.append(f"{ref} 0 R")
        objects.append(
            (
                "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
                f"/Resources << /Font << /F1 3 0 R >> >> /Contents {ref + 1} 0 R >>"
            ).encode()
        )
        objects.append(
            f"<< /Length {len(page)} >>\nstream\n".encode() + page + b"endstream"
        )
    objects[1] = (
        f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>".encode()
    )
    doc = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for n, obj in enumerate(objects, 1):
        offsets.append(len(doc))
        doc.extend(f"{n} 0 obj\n".encode() + obj + b"\nendobj\n")
    start, count = len(doc), len(objects) + 1
    doc.extend(f"xref\n0 {count}\n0000000000 65535 f \n".encode())
    for offset in offsets:
        doc.extend(f"{offset:010} 00000 n \n".encode())
    doc.extend(
        f"trailer\n<< /Size {count} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n".encode()
    )
    return bytes(doc)


def evidence_zip(run: dict, images: dict[str, bytes]) -> bytes:
    report = _public(run)
    entries = {"report.pdf": pdf_report(run)}
    missing = []
    for name in sorted({s["image"] for s in report["steps"] if s["image"]}):
        data = images.get(name, b"")
        if not data.startswith(b"\x89PNG\r\n\x1a\n"):
            missing.append(name)
            continue
        entries["images/" + name] = data
    report["missing_images"] = missing
    entries["report.json"] = json.dumps(report, ensure_ascii=False, indent=2).encode()
    out = BytesIO()
    with ZipFile(out, "w", compression=ZIP_DEFLATED) as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
        archive.writestr(
            "SHA256SUMS",
            "".join(
                f"{sha256(data).hexdigest()}  {name}\n"
                for name, data in entries.items()
            ),
        )
    return out.getvalue()
