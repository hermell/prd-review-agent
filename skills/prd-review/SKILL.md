---
name: prd-review
description: 마스터 PRD를 읽고 UX/디자인, 프론트엔드, 프론트엔드의 백엔드(BFF), 백엔드 코어뱅킹 개발설계서를 쓰기 전에 부족한 정보를 영역별 질문 리포트로 만든다. 마스터 PRD 검토, 설계 착수 전 갭 분석, PRD 보완 질문 요청, 답변 반영 재검토에 쓴다.
argument-hint: "[PRD 파일 경로] [--answers 답변 파일]"
allowed-tools: Read, Write, Edit, Glob, Grep, Agent, Bash(python3 "${CLAUDE_SKILL_DIR}/scripts/validate_report.py" *)
---

# PRD 설계 착수 갭 리뷰

입력: $ARGUMENTS

이 스킬은 영역별 검토를 서브에이전트에 나눠 맡기고, 결과를 하나의 갭 리포트로 합친 뒤 형식을 검사한다.

## 번들 파일

- 규칙: `${CLAUDE_SKILL_DIR}/references/review-rules.md`
- 체크리스트: `${CLAUDE_SKILL_DIR}/checklists/` 의 `common.md`, `ux-design.md`, `frontend.md`, `bff.md`, `core-banking.md`
- 리포트 형식: `${CLAUDE_SKILL_DIR}/templates/gap-report.md`
- 검사 스크립트: `${CLAUDE_SKILL_DIR}/scripts/validate_report.py`

## 0. 입력 확인

1. 입력에서 PRD 경로를 찾는다. 없으면 사용자에게 묻고 멈춘다. 파일이 없으면 그렇게 말하고 멈춘다.
2. 출력 경로 `REPORT`는 PRD와 같은 폴더의 `<PRD 파일명에서 확장자 뺀 것>.gap-report.md` 이다.
3. 작업 폴더 `WORK`는 PRD와 같은 폴더의 `.prd-review/<PRD 파일명에서 확장자 뺀 것>/` 이다.
4. `--answers <파일>`이 있거나 사용자가 답변 반영을 요청했고 `REPORT`가 이미 있으면 아래 `재검토 모드`로 간다.

## 1. 영역별 검토 (병렬)

아래 다섯 서브에이전트를 한 번의 응답에서 동시에 실행한다. 플러그인으로 설치했으면 이름 앞에 `prd-review-agent:`가 붙는다 (예: `prd-review-agent:ux-reviewer`). 사용 가능한 이름을 쓴다.

| 서브에이전트 | 체크리스트 | 출력 |
| --- | --- | --- |
| common-reviewer | common.md | `WORK/common.md` |
| ux-reviewer | ux-design.md | `WORK/ux.md` |
| fe-reviewer | frontend.md | `WORK/fe.md` |
| bff-reviewer | bff.md | `WORK/bff.md` |
| cb-reviewer | core-banking.md | `WORK/cb.md` |

각 프롬프트에는 절대 경로로 다음 네 줄을 넣는다.

```
PRD: <PRD 절대 경로>
규칙: <review-rules.md 절대 경로>
체크리스트: <해당 체크리스트 절대 경로>
출력: <WORK 안의 출력 파일 절대 경로>
```

서브에이전트를 쓸 수 없는 환경이면 같은 절차를 영역 순서대로 직접 수행해 같은 파일을 만든다.

## 2. 병합

다섯 결과 파일과 규칙 파일, 리포트 형식을 읽고 `REPORT`를 쓴다.

1. 영역 간 중복을 정리한다. 각 결과의 `다른 영역과 겹칠 수 있는 질문`과 질문 내용을 비교해, 같은 정보를 묻는 질문은 규칙의 `영역 간 중복` 순서에 따라 한 곳에만 남긴다. 남긴 블록의 `관련 ID`에 다른 ID를 모두 적고, 지운 쪽 판정 근거 끝에 `질문은 <ID>`를 붙인다. 판정 자체는 바꾸지 않는다.
2. 한 질문이 다른 질문의 답에 따라 달라지면(예: 조회 방식 충돌) 그 질문을 공통 질문 맨 앞에 둔다.
3. 영역별 질문이 15건을 넘으면 규칙의 `분량`대로 P2를 생략한다.
4. 요약 표를 센다. 충족/부분/누락/해당 없음은 체크리스트 기본 항목만 센다(`추가` 제외). P0/P1/P2는 그 영역 절에 남은 질문 블록 수에 생략한 P2 수를 더한다. `추가` 질문은 자기 영역 질문 수에 넣는다.
5. 요약 표 아래에 다음을 적는다.
   - `- 질문 N건(P0 a, P1 b, P2 c).` 와 `추가` 항목이 어디 들어 있는지
   - 중복을 정리한 ID 쌍 (`FE-03은 BFF-01에서 묻는다` 형식)
   - 가장 먼저 답해야 할 질문 한 개와 이유
6. 판정: P0 질문이 하나라도 있으면 `P0 해소 후 착수 가능`, 없으면 `설계 착수 가능`.
7. 판정 상세 표에는 공통, UX, FE, BFF, CB 순으로 모든 ID를 넣는다.

## 3. 검사

```
python3 "${CLAUDE_SKILL_DIR}/scripts/validate_report.py" "<REPORT>" --checklists "${CLAUDE_SKILL_DIR}/checklists"
```

오류가 나오면 리포트를 고치고 다시 검사한다. 세 번 고쳐도 남으면 남은 오류를 사용자에게 그대로 알린다. Python이 없으면 검사를 건너뛰었다고 알린다.

## 4. 보고

사용자에게 아래만 짧게 알린다.

- 리포트 경로와 판정
- 우선순위별 질문 수와 영역별 P0 수
- 가장 먼저 답해야 할 질문 한두 개
- 검사 결과

`WORK` 폴더는 지우지 않는다. 재검토와 디버깅에 쓴다.

## 재검토 모드

1. 기존 `REPORT`와 답변 파일(또는 대화로 받은 답)을 읽는다.
2. 답이 온 질문의 ID만 다시 판정한다. 서브에이전트는 쓰지 않는다.
   - 답이 설계에 바로 쓸 만큼 구체적이면 질문 블록을 지우고 판정을 `충족`으로 바꾸고 근거에 `답변 <날짜>`를 적는다.
   - 답이 일부만 채우면 `부분`으로 두고 질문을 남은 부분만 묻도록 고친다.
   - 답이 새 빈칸을 만들면 `추가` 질문을 만든다.
3. 검토일, 판정, 요약 표를 갱신하고 3단계 검사를 다시 돌린다.
