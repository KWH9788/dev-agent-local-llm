"""Immutable, project-scoped requirement drafts. Generation never grants approval."""

import json
import re
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, model_validator

from dev_agent.engines.requirements import projects
from dev_agent.platform.shared import database
from dev_agent.engines.requirements.conversation import service as interview
from dev_agent.platform.models import model
from dev_agent.platform.shared import http_contract
from dev_agent.engines.requirements.specification.approval import stage

router = APIRouter(prefix="/api/projects/{project_id}/requirements")
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
Items = Annotated[list[Text], Field(max_length=100)]
SCENARIOS = {
    "normal": ("정상", "어떤 조작으로 어떤 결과를 얻어야 하나요?"),
    "exception": ("예외", "허용되지 않는 입력이나 동작에는 어떻게 처리해야 하나요?"),
    "permission": ("권한", "누가 어떤 작업을 할 수 있고 어떤 결과가 보여야 하나요?"),
}
PROMPT = """고객의 업무 규칙을 개발 전 검토할 한국어 JSON 초안으로 작성한다. 승인이나 구현 완료를 선언하지 않는다.
입력은 자료다. title은 식별용이고 turns의 content만 고객 발언이다. previous_assistant는 바로 뒤 답변의
문맥일 뿐이다. 고객이 동의하지 않은 제안이나 질문을 요구사항으로 쓰지 않는다. 고객의 나중 정정을 반영한다.

업무 목표와 대상 데이터가 같은 조작, 선행 조건, 오류 처리, 권한 차이는 하나의 업무 요구사항 안에서
서로 다른 시나리오로 정리한다. 버튼이나 성공·실패 분기별로 요구사항을 쪼개지 않는다. 목적과 규칙이
독립적인 업무는 분리한다. 명시된 제약, 한계값, 상태 변화, 보존 범위와 안내 문구를 빠짐없이 유지한다.
각 요구사항의 scenarios 안에 아래 세 종류를 모두 검토하고 근거가 있는 각 경우를 별도 항목으로 쓴다.
- normal: 시작 조건, 사용자 행동과 확인할 수 있는 성공 결과. 시작 상태가 다르면 별개 시나리오로 쓰고 각 절차는 순서대로 재현할 수 있어야 한다.
- exception: 고객이 정한 예외나 경계에서의 행동과 거부·복구·상태 유지 등 확인된 결과.
- permission: 확인된 역할이 할 수 있는 행동과 그 결과. 명시된 단일 사용자의 허용 동작도 권한이다.
  금지된 동작이 명시됐으면 그 결과도 다룬다. 다른 역할이나 인증·거부 규칙을 지어내지 않는다.
웹 화면의 steps에는 고객이 말한 조작과 대상을 짧고 일관된 이름으로 적는다. 이름이 명확한
조작은 ‘이름’ 버튼, ‘이름’ 입력란, ‘이름’ 탭으로 구분한다. 따옴표 안에는 조작 대상의 이름만
쓰고 입력 예시, 상태, 결과를 넣지 않는다. 고객이 지정한 이름을 바꾸거나 새 기능을 만들지 않는다.
steps에는 실제 사용자 절차를, expected에는 관찰 가능한 결과를 적는다. 이미 설명된 업무 규칙으로부터
그 절차와 결과를 작성하며 고객에게 테스트 작성이나 기술 명세를 요구하지 않는다.

open_questions에는 고객이 명시한 미결정 항목과 구현 결과를 바꾸는 업무상 모호성만 남긴다.
선택적 연동과 핵심 업무를 구분한다. 연동 실패 시 유지할 데이터와 계속 가능한 작업이 명시돼 있으면
그대로 예외 시나리오에 반영한다. 요청에 없는 데이터 종류나 추가 입력·변환 기능을 가정한 질문을
만들지 않는다. 질문마다 고객 발언에 있는 실제 업무 결정인지, 후속 답변이 이미 정했는지 검토한다.
해결된 질문, 선택적 디자인 취향, 요청하지 않은 기능, 개발자가 정할 수 있는 구현 방식은 묻지 않는다.
핵심 동작·역할·예외에 근거가 없으면 해당 시나리오를 만들지 말고 빠진 업무 결정만 구체적으로 질문한다.
같은 결정을 두 번 묻지 않는다. 확인할 사항이 없으면 []이다. out_of_scope는 명시적으로 제외한 것만 쓴다.
purpose가 불명확하면 '미정', 정보가 없는 목록은 []로 쓴다. 아래 구조의 JSON 객체 하나만 출력한다.
{"purpose":"목적","roles":[{"name":"역할","permissions":["허용 작업"]}],
"in_scope":["포함 범위"],"out_of_scope":["제외 범위"],
"requirements":[{"title":"업무명","description":"확인된 모든 규칙",
"scenarios":[{"kind":"normal","steps":["절차"],"expected":"결과"},
{"kind":"exception","steps":["절차"],"expected":"결과"},
{"kind":"permission","steps":["절차"],"expected":"결과"}]}],"open_questions":[]}
"""


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Role(StrictModel):
    name: Text
    permissions: Items


class HttpCheck(StrictModel):
    id: Text
    source: Text
    request: http_contract.Step


class Scenario(StrictModel):
    kind: Literal["normal", "exception", "permission"]
    steps: Annotated[Items, Field(min_length=1)]
    expected: Text
    http_checks: list[HttpCheck] | None = Field(default=None, min_length=1, max_length=20)


class Requirement(StrictModel):
    title: Text
    description: Text
    scenarios: list[Scenario] = Field(max_length=30)

    @model_validator(mode="after")
    def check_sources(self):
        for scenario in self.scenarios:
            checks = scenario.http_checks or []
            if len({check.id for check in checks}) != len(checks):
                raise ValueError("HTTP check IDs must be unique within the scenario")
            sources = [self.description, scenario.expected, *scenario.steps]
            for check in checks:
                if not any(check.source in source for source in sources):
                    raise ValueError("HTTP check source must quote the approved requirement or scenario")
                http_contract.materialize_body(check.request.body)
                http_contract.materialize_body(check.request.expected.body)
        return self


class DraftContent(StrictModel):
    purpose: Text
    roles: list[Role] = Field(max_length=30)
    in_scope: Items
    out_of_scope: Items
    requirements: list[Requirement] = Field(max_length=100)
    open_questions: Items


class GenerateInput(BaseModel):
    request_id: UUID


def draft_schema():
    # Technical checks belong to the reviewed document, not the generated business draft.
    schema = DraftContent.model_json_schema()
    definitions = schema["$defs"]
    definitions["Scenario"]["properties"].pop("http_checks")
    schema["$defs"] = {cls.__name__: definitions[cls.__name__] for cls in (Role, Requirement, Scenario)}
    return schema


def validate_content(answer):
    try:
        content = DraftContent.model_validate_json(answer).model_dump()
    except ValidationError:
        raise model.ModelError("invalid_document") from None
    strip_empty_checks(content)
    # IDs are local to this immutable document version, never inferred cross-version matches.
    for index, requirement in enumerate(content["requirements"], 1):
        requirement["id"] = f"REQ-{index:03d}"
    return content


def analysis_request(title, turns):
    # A reply can clarify the preceding question. The final assistant suggestion has no customer reply yet.
    return {"title": title, "turns": [
        {"sequence": turn["sequence"], "content": turn["content"],
         "previous_assistant": turns[i - 1]["answer"] if i else None}
        for i, turn in enumerate(turns)
    ]}


def missing_kinds(requirement):
    present = {scenario["kind"] for scenario in requirement["scenarios"]}
    return [kind for kind in SCENARIOS if kind not in present]


def complete_single_user_grant(content, turns):
    """Reuse an existing workflow only for a documented single-role grant in a new draft."""
    roles = content["roles"]
    if content["open_questions"] or len(roles) != 1 or roles[0]["name"] != "단일 사용자":
        return
    statements = [sentence for turn in turns for sentence in re.split(r"[.!?。\n]", turn["content"]) if sentence.strip()]
    source = "\n".join(statements)
    if not re.search(r"단일\s*사용자", source) or not re.search(r"로그인(?:은|이)?\s*없", source):
        return
    restrictions = r"관리자|권한|인증|금지|제한|불허|불가|허가|차단|못하|않|로그인\s*(?:필수|필요)|사용자별|철회|취소|하지\s*말"
    if re.search(restrictions, source):
        return
    operations = re.compile(r"(?<![가-힣])(추가|등록|수정|삭제|조회|저장|편집)(?=$|[\s,·./]|한다|이|을|를|과|와)")
    for item in content["requirements"]:
        cases = item["scenarios"]
        if missing_kinds(item) != ["permission"] or len(cases) >= 30:
            continue
        for case in cases:
            if case["kind"] != "normal" or re.search(restrictions, " ".join(case["steps"])):
                continue
            workflow = " ".join(case["steps"])
            actions = set(operations.findall(workflow))
            if not actions:
                continue
            supported = set()
            for permission in roles[0]["permissions"]:
                if re.search(restrictions + r"|거부|없", permission):
                    continue
                for statement in statements:
                    if re.search(r"거부|제외|안\s*됨|하지\s*말|취소|철회", statement):
                        continue
                    common = actions.intersection(operations.findall(permission), operations.findall(statement))
                    subjects = [word for word in re.findall(r"[가-힣A-Za-z]{2,}", permission)
                                if not operations.fullmatch(word) and word not in {"사용자", "단일", "가능", "작업"}]
                    if any(word in workflow and word in statement for word in subjects):
                        supported.update(common)
            if supported == actions and len(case["steps"][0]) <= 3990:
                first, *rest = case["steps"]
                first = re.sub(r"^(?:단일 )?사용자(?:가|는)?\s+", "", first)
                cases.append(dict(kind="permission", steps=["단일 사용자가 " + first, *rest],
                                  expected=case["expected"]))
                break


def merge_gap(content, index, scenario, turns):
    item = content["requirements"][index]
    if scenario["kind"] not in missing_kinds(item) or scenario.get("http_checks"):
        return
    quotes = [*scenario["steps"], scenario["expected"]]
    if all(len(text.strip()) >= 2 and any(text in turn["content"] for turn in turns) for text in quotes):
        item["scenarios"].append(scenario)


def review_gaps(answer, turns):
    original = validate_content(answer)
    complete_single_user_grant(original, turns)
    gaps = {item["id"]: missing_kinds(item) for item in original["requirements"] if missing_kinds(item)}
    if not gaps or original["open_questions"] or len(turns) < 2:
        return original
    payload = {"draft": original, "missing": gaps, "customer": [t["content"] for t in turns]}
    try:
        reviewed = validate_content(model.generate(
            [{"role": "user", "content": json.dumps(payload, ensure_ascii=False)}],
            prompt=PROMPT + "\n초안의 순서·제목·설명을 유지하고 missing 시나리오만 보완한다. "
            "같은 요구사항에 대한 고객 원문에 명시된 절차와 결과만 각각 그대로 인용한다. "
            "구현 세부 선택은 묻지 않는다. 근거가 없으면 비워 둔다.",
            max_tokens=4096, schema=draft_schema()))
    except model.ModelError:
        return original
    if reviewed["open_questions"]:
        return original
    for i, (before, after) in enumerate(zip(original["requirements"], reviewed["requirements"])):
        if all(before[k] == after[k] for k in ("title", "description")):
            for scenario in after["scenarios"]:
                merge_gap(original, i, scenario, turns)
    return original


def model_draft(answer, *, turns=(), review=False):
    content = review_gaps(answer, turns) if review else validate_content(answer)
    complete_single_user_grant(content, turns)
    questions = list(dict.fromkeys(content["open_questions"]))
    # If the model left a gap without a question, make the missing decision actionable in chat.
    if not questions:
        for item in content["requirements"]:
            prompts = [SCENARIOS[kind][1] for kind in missing_kinds(item)]
            if prompts:
                questions.append(f'{item["title"][:120]} · {" ".join(prompts)}')
    content["open_questions"] = questions
    return content


def strip_empty_checks(content):
    for requirement in content["requirements"]:
        for scenario in requirement["scenarios"]:
            if scenario.get("http_checks") is None:
                scenario.pop("http_checks", None)
    return content


def recover_if_abandoned(db, pending):
    if pending and db.execute("SELECT pg_try_advisory_lock(%s) AS acquired", (database.LOCK,)).fetchone()["acquired"]:
        try:
            interview.recover(db)
        finally:
            db.execute("SELECT pg_advisory_unlock(%s)", (database.LOCK,))


@router.get("")
def list_drafts(project_id: int):
    with database.connection() as db:
        projects.require_project(db, project_id)
        pending = db.execute("SELECT 1 FROM requirement_draft WHERE project_id=%s AND status='pending'", (project_id,)).fetchone()
        recover_if_abandoned(db, pending)
        with db.transaction():
            db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            rows = db.execute("""SELECT d.id, d.project_id, d.version, d.schema_version, d.status, d.error, d.model,
                d.created_at, d.finished_at, d.parent_id, d.origin, a.approved_at, a.approved_by
                FROM requirement_draft d LEFT JOIN requirement_approval a ON a.document_id=d.id
                WHERE d.project_id=%s ORDER BY d.version DESC""", (project_id,)).fetchall()
            workflow_stage = "interview"
            if rows:
                latest = require_document(db, project_id, rows[0]["id"])
                workflow_stage = review_document(db, latest)["workflow_stage"]
    return {"drafts": rows, "workflow_stage": workflow_stage}


@router.get("/{draft_id}")
def get_draft(project_id: int, draft_id: UUID):
    with database.connection() as db:
        projects.require_project(db, project_id)
        row = db.execute("SELECT * FROM requirement_draft WHERE project_id=%s AND id=%s", (project_id, draft_id)).fetchone()
        if not row:
            raise HTTPException(404, "요구사항 초안이 없습니다.")
        if row["status"] == "pending":
            recover_if_abandoned(db, True)
            row = db.execute("SELECT * FROM requirement_draft WHERE project_id=%s AND id=%s", (project_id, draft_id)).fetchone()
    return row


@router.post("")
def generate_draft(project_id: int, data: GenerateInput):
    with database.connection() as db:
        database.acquire(db)
        try:
            project = projects.require_project(db, project_id)
            interview.recover(db)
            existing = db.execute("SELECT * FROM requirement_draft WHERE id=%s", (data.request_id,)).fetchone()
            if existing:
                if existing["project_id"] != project_id or existing["origin"] != "model":
                    raise HTTPException(409, "다른 프로젝트 또는 편집 요청의 ID를 사용할 수 없습니다.")
                return existing
            turns = db.execute("""SELECT sequence, content, answer FROM interview_turn
                WHERE project_id=%s AND status='completed' ORDER BY sequence""", (project_id,)).fetchall()
            if not turns:
                raise HTTPException(409, "완료된 인터뷰 대화가 필요합니다. 먼저 인터뷰를 진행하세요.")
            if sum(len(t["content"]) + len(t["answer"]) for t in turns) > 60000:
                raise HTTPException(409, "초안 생성에 사용할 대화 길이 한도를 초과했습니다. 기록은 보존됩니다.")
            version = db.execute("SELECT COALESCE(MAX(version), 0)+1 AS next FROM requirement_draft WHERE project_id=%s", (project_id,)).fetchone()["next"]
            db.execute("""INSERT INTO requirement_draft(id, project_id, version, source_turns, status, model)
                VALUES (%s, %s, %s, %s, 'pending', %s)""", (data.request_id, project_id, version, Jsonb(turns), model.MODEL))
            try:
                answer = model.generate([{"role": "user", "content": json.dumps(analysis_request(project["title"], turns), ensure_ascii=False)}],
                                        prompt=PROMPT, max_tokens=4096, schema=draft_schema())
                content = model_draft(answer, turns=turns, review=True)
                db.execute("""UPDATE requirement_draft SET content=%s, status='completed', finished_at=now()
                    WHERE id=%s""", (Jsonb(content), data.request_id))
            except model.ModelError as error:
                db.execute("""UPDATE requirement_draft SET status='failed', error=%s, finished_at=now()
                    WHERE id=%s""", (str(error), data.request_id))
            return db.execute("SELECT * FROM requirement_draft WHERE id=%s", (data.request_id,)).fetchone()
        finally:
            db.execute("SELECT pg_advisory_unlock(%s)", (database.LOCK,))


class EditableRequirement(Requirement):
    id: Text | None = None


class EditableContent(DraftContent):
    requirements: list[EditableRequirement] = Field(max_length=100)


class RevisionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: UUID
    base_version: int = Field(ge=1, strict=True)
    expected_latest_version: int = Field(ge=1, strict=True)
    change_note: Text
    content: EditableContent


class ApprovalInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1, strict=True)
    confirmed: bool = Field(strict=True)


def require_document(db, project_id, draft_id):
    projects.require_project(db, project_id)
    row = db.execute("SELECT * FROM requirement_draft WHERE project_id=%s AND id=%s", (project_id, draft_id)).fetchone()
    if not row:
        raise HTTPException(404, "요구사항 문서가 없습니다.")
    return row


def review_document(db, row):
    approval = db.execute("SELECT * FROM requirement_approval WHERE document_id=%s", (row["id"],)).fetchone()
    latest = db.execute("SELECT MAX(version) AS version FROM requirement_draft WHERE project_id=%s", (row["project_id"],)).fetchone()["version"]
    blockers = []
    if approval and approval["version"] != row["version"]:
        blockers.append("승인 기록의 문서 버전이 일치하지 않습니다.")
    if row["schema_version"] != 1:
        blockers.append("지원하지 않는 문서 형식 버전입니다.")
    if latest != row["version"]:
        blockers.append("최신 문서 버전이 아닙니다. 최신 버전을 검토하세요.")
    last_turn = db.execute("SELECT MAX(sequence) AS sequence FROM interview_turn WHERE project_id=%s", (row["project_id"],)).fetchone()["sequence"]
    if not row["source_turns"] or row["source_turns"][-1]["sequence"] != last_turn:
        blockers.append("반영되지 않은 대화가 있습니다. 실패한 입력은 다시 전송하고 새 초안을 생성하세요.")
    if row["status"] != "completed" or row["content"] is None:
        blockers.append("문서 생성이 완료되지 않았습니다.")
    else:
        try:
            content = strip_empty_checks(EditableContent.model_validate(row["content"]).model_dump())
        except ValidationError:
            blockers.append("문서 형식 또는 필수 항목을 확인하세요.")
        else:
            if content["open_questions"]:
                blockers.append("미정 사항·추가 질문을 해결한 뒤 승인하세요.")
            if not content["roles"] or any(not role["permissions"] for role in content["roles"]):
                blockers.append("사용자 역할과 역할별 권한이 필요합니다.")
            if not content["in_scope"]:
                blockers.append("포함 범위가 필요합니다.")
            if not content["requirements"]:
                blockers.append("승인할 요구사항이 필요합니다.")
            ids = [requirement["id"] for requirement in content["requirements"]]
            if any(not identifier for identifier in ids) or len(set(ids)) != len(ids):
                blockers.append("요구사항 ID를 확인하세요.")
            for requirement in content["requirements"]:
                present = {scenario["kind"] for scenario in requirement["scenarios"]}
                missing = {"normal": "정상", "exception": "예외", "permission": "권한"}
                for kind, label in missing.items():
                    if kind not in present:
                        blockers.append(f'{requirement["id"]}: {label} 시나리오와 기대 결과가 필요합니다.')
            if any(scenario.get("http_checks") for requirement in content["requirements"] for scenario in requirement["scenarios"]):
                try:
                    document = {"content": content}
                    http_contract.validate_http(http_contract.approved_plan(document), document)
                except ValueError as error:
                    blockers.append("HTTP 세부 검사 목록을 확인하세요: " + str(error))
            text = json.dumps(content, ensure_ascii=False)
            if re.search(r"(?i)(?<![가-힣A-Za-z])(미정|미확정|TODO|TBD|확인 필요|추후 결정)(?![가-힣A-Za-z])", text):
                blockers.append("문서에 미정·미확정 표시가 남아 있습니다.")
    workflow_stage = stage(reviewable=not blockers, approved=approval is not None)
    return {"document_id": row["id"], "version": row["version"], "latest_version": latest,
            "blockers": blockers, "approval": approval,
            "workflow_stage": workflow_stage,
            "can_approve": workflow_stage == "awaiting_approval",
            "available_for_implementation": workflow_stage == "implementation_ready"}


def require_approved_document(db, project_id, draft_id, version):
    row = require_document(db, project_id, draft_id)
    review = review_document(db, row)
    if row["version"] != version or not review["available_for_implementation"]:
        raise HTTPException(409, "이 문서 버전을 현재 개발 기준으로 사용할 수 없습니다. 최신 문서와 승인을 확인하세요.")
    return row, review["approval"]


@router.get("/{draft_id}/review")
def review_draft(project_id: int, draft_id: UUID):
    with database.connection() as db:
        # A single snapshot keeps a concurrent new version from producing inconsistent review metadata.
        with db.transaction():
            db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            return review_document(db, require_document(db, project_id, draft_id))


@router.post("/{draft_id}/revisions")
def revise_draft(project_id: int, draft_id: UUID, data: RevisionInput):
    with database.connection() as db:
        database.acquire(db)
        try:
            base = require_document(db, project_id, draft_id)
            payload = data.model_dump(mode="json")
            existing = db.execute("SELECT * FROM requirement_draft WHERE id=%s", (data.request_id,)).fetchone()
            if existing:
                if existing["project_id"] != project_id or existing["parent_id"] != draft_id or existing["revision_request"] != payload:
                    raise HTTPException(409, "같은 요청 ID에 다른 편집 내용을 사용할 수 없습니다.")
                return existing
            if base["status"] != "completed" or base["schema_version"] != 1 or data.base_version != base["version"]:
                raise HTTPException(409, "편집할 문서 버전을 확인하세요.")
            latest = db.execute("SELECT MAX(version) AS version FROM requirement_draft WHERE project_id=%s", (project_id,)).fetchone()["version"]
            if latest != data.expected_latest_version:
                raise HTTPException(409, "다른 화면에서 새 버전이 저장됐습니다. 편집 내용은 유지됩니다. 최신 버전과 비교한 뒤 다시 편집하세요.")
            content = strip_empty_checks(data.content.model_dump())
            previous_ids = {requirement["id"] for requirement in base["content"]["requirements"]}
            supplied = [requirement["id"] for requirement in content["requirements"] if requirement["id"] is not None]
            if len(set(supplied)) != len(supplied) or not set(supplied).issubset(previous_ids):
                raise HTTPException(409, "기존 요구사항 ID는 중복 없이 유지하고 새 요구사항 ID는 비워 두세요.")
            for requirement in content["requirements"]:
                if requirement["id"] is None:
                    requirement["id"] = "REQ-" + uuid4().hex
            return db.execute("""INSERT INTO requirement_draft
                (id, project_id, version, source_turns, content, status, model, parent_id, origin, change_note, revision_request, finished_at)
                VALUES (%s, %s, %s, %s, %s, 'completed', %s, %s, 'operator', %s, %s, now()) RETURNING *""",
                (data.request_id, project_id, latest + 1, Jsonb(base["source_turns"]), Jsonb(content),
                 base["model"], draft_id, data.change_note, Jsonb(payload))).fetchone()
        finally:
            db.execute("SELECT pg_advisory_unlock(%s)", (database.LOCK,))


@router.post("/{draft_id}/approval")
def approve_draft(project_id: int, draft_id: UUID, data: ApprovalInput):
    if not data.confirmed:
        raise HTTPException(422, "대상 문서를 직접 검토하고 승인 확인을 선택하세요.")
    with database.connection() as db:
        database.acquire(db)
        try:
            row = require_document(db, project_id, draft_id)
            if data.version != row["version"]:
                raise HTTPException(409, "승인 대상 버전이 일치하지 않습니다.")
            review = review_document(db, row)
            # Replaying a recorded approval returns its original timestamp, never approval of a newer version.
            if review["approval"]:
                if review["approval"]["version"] != row["version"]:
                    raise HTTPException(409, "승인 기록의 문서 버전이 일치하지 않습니다.")
                return review["approval"]
            if not review["can_approve"]:
                raise HTTPException(409, "승인 전 확인: " + " / ".join(review["blockers"]))
            return db.execute("""INSERT INTO requirement_approval(document_id, version, approved_by)
                VALUES (%s, %s, 'initial-operator') RETURNING *""", (draft_id, data.version)).fetchone()
        finally:
            db.execute("SELECT pg_advisory_unlock(%s)", (database.LOCK,))


@router.get("/{draft_id}/approved")
def approved_document(project_id: int, draft_id: UUID, version: int):
    with database.connection() as db:
        database.acquire(db)
        try:
            row, approval = require_approved_document(db, project_id, draft_id, version)
            return {"document": row, "approval": approval}
        finally:
            db.execute("SELECT pg_advisory_unlock(%s)", (database.LOCK,))
