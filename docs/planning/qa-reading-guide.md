# 로컬 QA 모델 비교를 위한 선행연구 읽기 안내

2026-12-15 · [연구 원칙](research-principles.md) · [실험 방법과 검산 예제](qa-study-methods.md)

**처음에는 1~3번만 읽어도 실험의 핵심을 설명할 수 있다.** 각각 무엇을 정답으로 삼는지, 오류를 보고한 것과 목표 결함을 찾은 것이 어떻게 다른지, 실패한 실행에 쓴 에너지를 왜 더하는지 확인한다. 아래 번호는 읽는 순서다.

## 먼저 읽을 세 편

### 1. WebTestPilot — 정답은 어디에서 오는가

[WebTestPilot: Agentic End-to-End Web Testing against Natural Language Specification by Inferring Oracles with Symbolized GUI Elements](https://arxiv.org/html/2602.11724v3) · [FSE 2026 발표 정보](https://conf.researchr.org/details/fse-2026/fse-2026-research-papers/207/WebTestPilot-Agentic-End-to-End-Web-Testing-against-Natural-Language-Specification-b) · [PDF](https://arxiv.org/pdf/2602.11724v3)

1. **§5.1, 표 2.** BookStack 27건, Indico 25건, InvoiceNinja 25건, PrestaShop 23건으로 총 100개 요구사항이다. 정상 사용 절차에 근거해 과제를 구성하고 JavaScript로 특정 상태를 바꿔 결함을 재현한다. 실제 서비스에서 자연 발생한 결함 100건으로 표현하면 안 된다. 공개 저장소의 현재 사례 수는 선택한 커밋에서 다시 센다.
2. **§5.2~5.3, 표 4.** 행동을 끝냈는지와 잘못된 결과를 알아봤는지를 구분한다. 결함이 있는 단계에서 검사 조건이 실패했는지, 다른 단계에서 잘못 경고했는지를 센다. 우연히 맞은 판정을 걸러내려고 연구자들이 생성된 검사 조건의 의미도 직접 검토했다. 보고된 정밀도와 재현율 각 0.96은 이 정의에 해당한다. 100건 중 96건을 찾았다고 역산할 수 없다.
3. **§5.4, 표 5.** GPT-4.1과 Qwen2.5-VL 3B·7B·32B·72B를 다룬다. 표의 TC와 CT는 입력 변형에 따른 과제 완료와 올바른 수행 경로를 나타낸다. 이 표만으로 어떤 모델이 결함을 가장 잘 찾거나 에너지를 덜 쓰는지 결정할 수 없다.

**직접 대조할 자료.** [실행 안내의 SoM Mode](https://github.com/code-philia/WebTestPilot/blob/main/README.md)에서 기본 실행과 논문 설정을 비교한다. 논문 설정은 화면 요소 위치를 찾는 별도 모델을 쓴다. [벤치마크의 사례 형식](https://github.com/code-philia/WebTestPilot-benchmark)에서 action과 expectation은 공개 입력, solution과 action_check 등은 평가자 자료로 나눈다. 선택 항목인 assertion_check는 정답 경로에서 결함을 관찰할 수 있는지 확인한다. 이 값 하나로 에이전트가 결함을 보고했다고 판정할 수 없다.

### 2. CATJudge / CATTest — 앱을 불합격시킨 이유가 맞았는가

[Framework and Benchmark for Code-Driven Agentic Testing in Web Development](https://aclanthology.org/2026.emnlp-main.2075/) · EMNLP 2026 · [§3.3.2와 표 1](https://arxiv.org/html/2609.00081v1)

프로젝트가 검사를 통과하지 못했다는 판정을 양성으로 놓고 정확도·정밀도·재현율·F1을 계산한다. 세부 결함 발견은 별도로 평가한다. 예를 들어 가격 계산 오류를 넣은 앱에서 글꼴 문제만 보고해도 앱 분류는 맞을 수 있다. 이때 가격 오류는 놓쳤다.

**가져올 부분.** 두 평가를 분리하는 원리와 이진 분류 지표를 사용한다. 여기서는 앱 전체 대신 지정한 시나리오 한 번을 판정한다. 세부 평가는 삽입한 목표 위반과 실제 증거의 일치를 확인한다. CATJudge의 세부 점수나 프로젝트 단위 결과와 수치를 직접 비교하지 않는다.

### 3. Energy per Successful Goal — 실패 비용은 어디로 가는가

[Energy per Successful Goal: Goal-Level Energy Accounting for Agentic AI Systems](https://arxiv.org/html/2605.22883v1) · arXiv · §1.2, §3, §4.5~4.6

한 번의 호출에 들어간 에너지가 작아도 반복 실패하면 목표 달성 비용은 커진다. 어떤 장비와 어느 시간 구간을 측정했는지 먼저 정하고 실패·재시도까지 같은 목표에 귀속한다.

**직접 계산.** 세 번에 각각 1, 2, 3Wh를 쓰고 두 번 탐지했다면 성공당 비용은 6÷2 = 3Wh다. 성공한 두 실행만 더하면 실패하기 쉬운 모델에 유리하다. 우리 연구에서는 결함 조건의 모든 시도에 든 센서 측정 에너지를 증거로 확인한 탐지 횟수로 나눈다. 이는 앞선 원리를 QA에 적용한 지표다.

## 설계를 검토할 때 읽을 여섯 편

| 순서·원문 | 먼저 볼 곳 | 우리 설계에 적용하는 판단 |
|---|---|---|
| 4. [GUITAR-Bench: Benchmarking GUI Agents for Oracle-Free Traversal Testing with Synthesized Defects](https://arxiv.org/html/2611.35635v1) · arXiv | Evaluation Metrics의 Reach, Recall, Rec. given Reach | 결함 화면에 못 간 경우와 도달하고도 놓친 경우를 분리한다. 다른 결함 보고를 무조건 허위로 처리하지 않는다. 자유 탐색과 지정 시나리오 수행은 구분한다. |
| 5. [WebTestBench: Evaluating Computer-Use Agents towards End-to-End Automated Web Testing](https://arxiv.org/html/2603.25226v1) · arXiv | §3.3, 표 2 | 검사 항목 누락과 오판을 구분한다. 이 논문에서는 정상 항목 미검사도 TN이 될 수 있다. 우리 실험에서 중단된 실행은 정상으로 세지 않는다. |
| 6. [WABER: Evaluating Reliability and Efficiency of Web Agents with Existing Benchmarks](https://www.microsoft.com/en-us/research/wp-content/uploads/2025/04/134_WABER_Web_Agent_Benchmarki.pdf) · 저자 공개본 | PDF 1~2, 5쪽 | 성공률이 같아도 시간과 토큰 사용량이 다를 수 있다. 비용 항목을 따로 제시하고 토큰 수를 전력량으로 환산하지 않는다. |
| 7. [Measuring the Inference Energy Efficiency of Open-Weight LLMs across Benchmarks, Reasoning Modes, and Hardware](https://arxiv.org/html/2610.14389v1) · arXiv | 부록 B.2, 그림 12 | 총에너지를 정답 수로 나누면 정답이 드물 때 값이 크게 흔들린다. 분자와 분모를 함께 공개한다. 집계 점수에 과제 수를 곱해 성공 건수를 추산하지 않는다. |
| 8. [The Hitchhiker’s Guide to Testing Statistical Significance in Natural Language Processing](https://aclanthology.org/P18-1128/) · ACL 2018 | [PDF 5~6쪽](https://aclanthology.org/P18-1128.pdf), McNemar와 paired bootstrap | 같은 문제에 대한 두 모델의 결과를 짝지어 비교한다. 이 논문의 통계 원리를 차용한다. 반복 실행을 사례별로 묶는 방식은 이번 설계의 선택이다. |
| 9. [SWEeper-Bench: Can Agents Discover Bugs in Interactive Software?](https://arxiv.org/html/2610.14096v1) · arXiv | 목표 결함 선정과 §4의 발견·수정 구분 | 목표 결함을 미리 알려 주면 과제가 달라진다. 수정 성공을 탐지 성공으로 대체하지 않는다. 코드 접근과 수정까지 포함하는 연구와 우리 범위를 구분한다. |

## 이 연구가 추가로 확인할 질문

선행연구에는 이미 모델 크기 비교, 분류와 결함 발견의 구분, 성공당 에너지 계산이 있다. 따라서 이들 자체를 새 방법이라고 주장하지 않는다. **같은 DGX 환경에서 검사 완료율이나 앱 분류 F1으로 선택한 모델이 실제 목표 결함 탐지율과 탐지당 Wh로도 좋은 선택인지**를 짝지은 자료로 검토한다. 순위가 같아도 그대로 보고한다. 서로 다른 논문에서 발표한 점수를 한 순위표로 합치지 않는다.

이 목록은 웹 테스트·에이전트 효율·성공당 에너지·짝지은 비교를 중심으로 선택한 원문 검토다. 체계적 문헌고찰이나 최초성 증명은 아니다. arXiv 표시는 검토한 판본을 뜻한다. 투고 전 최종 출판본과 서지정보, 같은 장비·과제에서 유사한 비교를 수행한 후속 연구를 다시 확인한다.
