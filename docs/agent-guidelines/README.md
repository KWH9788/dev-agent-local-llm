# 팀 공통 에이전트 지침

이 폴더는 개인 스킬 설치 없이 같은 구현·검증 원칙을 읽도록 원문 사본과 저장소 고유 규칙을 보관한다. 적용 시점과 프로젝트 규칙은 [루트 AGENTS.md](../../AGENTS.md)를 따른다.

## 팀원 사용 방법

1. 작업 중인 변경을 보존하면서 최신 main을 반영한다.
2. AGENTS.md를 읽는 에이전트는 저장소 루트에서 작업을 시작한다. 기존 CLAUDE.md도 `@AGENTS.md`로 연결되어 있다.
3. 다른 도구는 프로젝트 지침 기능에 루트 AGENTS.md를 연결하거나, 세션 시작 시 해당 파일과 연결 문서를 읽도록 요청한다. 도구별 자동 로딩 여부는 실제 사용 환경에서 확인한다.

매 프롬프트에 원칙을 반복하거나 개인 스킬을 별도로 설치할 필요는 없다. 문서 연결은 에이전트의 준수를 기술적으로 보장하지 않는다. 실행 증거와 PR 필수 검사를 확인하며, 현재 문서 CI는 제품 기능이나 에이전트 행동을 검증하지 않는다.

`install-anti-slop`은 프로젝트의 Oxlint 설치·갱신 작업용이며 상시 행동 원칙에 포함하지 않는다. 프런트엔드 검사 환경을 구성할 때 별도 적용한다.

## 출처와 갱신

저장소 고유 규칙인 [평가 과제 특화 개선 금지](generalizable-improvements.md)는 2026-11-12 사용자 지시에 따라 계획 채택 전부터 적용한다. 제품의 정답 의존·평가 우회와 사용자에게 기술적 검사 작성을 넘기는 해법을 금지한다. 일반 원인과 공통 원리, 독립 판별을 먼저 기록하며 지침 자체가 행동의 완전한 자동 차단을 보장하지는 않는다.

2026-10-10에 설치되어 있던 아래 개인 스킬의 SKILL.md를 내용 변경 없이 복사했다. 각 원본의 정확한 커밋은 설치 시 기록되지 않았으므로 미확인이다. 이 저장소의 Git 이력이 팀에 적용된 사본을 식별한다. 갱신은 원문과 차이를 검토한 PR로 진행하며 자동으로 덮어쓰지 않는다.

- [karpathy-guidelines.md](karpathy-guidelines.md): [multica-ai/andrej-karpathy-skills](https://github.com/multica-ai/andrej-karpathy-skills/blob/main/skills/karpathy-guidelines/SKILL.md). 원문 메타데이터의 MIT 표기를 보존했다.
- [verification-before-completion.md](verification-before-completion.md): [obra/superpowers](https://github.com/obra/superpowers/blob/main/skills/verification-before-completion/SKILL.md). MIT, Copyright (c) 2025 Jesse Vincent. [라이선스 전문](superpowers-LICENSE.txt)을 함께 보관한다.
