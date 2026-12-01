# 승인 문서와 공식 API 검색 결과의 인계 점검

기준 커밋은 `0dc141a`다. B측 인계안을 현재 생성기의 문서 구조와 대조한다. 합성 입력을 사용하며 실제 고객 승인이나 A 담당자의 수령을 뜻하지 않는다.

## 적용 결정

CORE-001·002의 문서 인계와 버전 추적, CORE-004의 승인 기준 보존을 확인한다.

## 변경 내용

[생성 서비스](../../../../backend/src/dev_agent/features/generation/service.py)는 승인 상태를 확인한 뒤 문서 ID·버전·내용을 고정한다. 합류 시 이 스냅샷의 각 요구사항 제목과 설명을 B의 검색 입력으로 사용한다. 제외 범위·미해결 질문·기술 검사·기대값은 검색 입력에 더하지 않는다. 제목·설명에 없는 지표는 누락될 수 있다.

B는 문서 ID·버전과 함께 `references` 목록을 제공한다. 각 항목은 요구사항 ID와 [기존 검색 응답](2026-12-01-track-b-world-bank.md)을 담는다. 결과가 없어도 그 요구사항 ID와 빈 배열을 남긴다. A는 문서 ID·버전을 확인하고 공식 자료를 승인 내용과 별개의 참고 자료로 전달한다. API 예시에 등장하는 국가·연도·값은 승인 기준이 아니다. CORE-001·002·004를 적용한다.

## 재현용 점검

백엔드 컨테이너의 표준 입력으로 기존 세계은행 캐시 JSON을 전달해 아래 코드를 실행한다. 현재 제품의 요구사항 검증 함수와 검색 함수를 사용하고, 제안한 인계 구조를 JSON으로 왕복한다.

```python
import json
import sys
from dev_agent.features import official_docs
from dev_agent.features.requirements.service import validate_content

snapshot = json.load(sys.stdin)
content = validate_content(json.dumps({
    "purpose": "국가 통계 조회", "roles": [], "in_scope": ["통계와 메모"],
    "out_of_scope": ["기대수명"], "open_questions": [],
    "requirements": [
        {"title": "통계 조회", "description": "국가별 인구를 보여준다.", "scenarios": []},
        {"title": "메모 작성", "description": "메모를 저장한다.", "scenarios": []},
    ],
}))
approved = {"document_id": "00000000-0000-0000-0000-000000000001", "version": 3,
            "schema_version": 1, "content": content}
before = json.dumps(approved, sort_keys=True)
references = []
for req in approved["content"]["requirements"]:
    result = official_docs.search(snapshot, req["title"] + " " + req["description"])
    references.append({"requirement_id": req["id"], **result})
handoff = {"document_id": approved["document_id"], "version": approved["version"],
           "references": references}
received = json.loads(json.dumps(handoff))
assert (received["document_id"], received["version"]) == (approved["document_id"], 3)
first, second = received["references"]
assert [first["requirement_id"], second["requirement_id"]] == ["REQ-001", "REQ-002"]
original = next(doc for doc in snapshot["documents"] if doc["indicator"] == "SP.POP.TOTL")
assert first["documents"] == [original] and second["documents"] == []
assert all(ref["retrieved_at"] == snapshot["retrieved_at"] for ref in received["references"])
assert json.dumps(approved, sort_keys=True) == before
print("PASS", first["requirement_id"], original["indicator"], second["requirement_id"], [])
```

## 검증 결과

2026-12-01, 네트워크 차단 Docker에서 위 점검을 실행해 `PASS REQ-001 SP.POP.TOTL REQ-002 []`와 종료 코드 0을 확인했다. 최초 파일 마운트 방식은 컨테이너 계정의 캐시 읽기 권한 오류로 실패했다. 재실행은 파일 권한을 유지하고 호스트에서 공개 캐시 내용만 표준 입력으로 전달했다.

## 미완료 및 열린 질문

[현재 코드 생성 요청](../../../../backend/src/dev_agent/features/generation/code_model.py)은 승인 스냅샷을 입력으로 받는다. 이번 점검 범위는 인계 데이터 직렬화까지다. A의 CRUD·재로딩 합류 판정과 인계안 수령, 생성 모델 입력에서 실제 문서·출처 확인, 검색 유무별 첫 실행 비교가 남았다. 생성 앱의 [실행 컨테이너](../../../../scripts/runtime/run-generated.sh)는 외부 네트워크가 차단되어 있어 실제 API 비교에 사용할 허용 경로도 합류 시 확인해야 한다.
