# prd-review-agent

마스터 PRD를 읽고, 개발설계서를 쓰기 전에 영역별로 부족한 정보를 질문 목록으로 돌려주는 Claude Code 에이전트입니다.

대상 영역은 UX/디자인, 프론트엔드, 프론트엔드의 백엔드(BFF), 백엔드(코어뱅킹: 계정계와 MSA)입니다.

## 구성

```
.claude/agents/prd-gap-reviewer.md   에이전트 정의
checklists/                          영역별 필수 정보 체크리스트
  common.md  ux-design.md  frontend.md  bff.md  core-banking.md
templates/gap-report.md              출력 리포트 형식
examples/                            예시 PRD와 갭 리포트
  virtual-institution-inquiry/       가상 기관 조회 PRD 예제 (질문 56건)
```

## 사용법

1. 이 저장소를 클론하거나, `.claude/agents/`, `checklists/`, `templates/`를 작업할 프로젝트에 복사합니다.
2. Claude Code에서 다음처럼 요청합니다.

```
prd-gap-reviewer 에이전트로 docs/master-prd.md 를 검토해줘
```

3. PRD와 같은 폴더에 `<PRD 파일명>.gap-report.md`가 생깁니다.
4. 답변을 받은 뒤 "답변 반영해서 다시 검토해줘"라고 하면 남은 질문만 다시 정리합니다.

## 체크리스트 고치기

항목을 추가하거나 우선순위를 바꾸려면 `checklists/`의 표만 고치면 됩니다. 에이전트는 실행할 때마다 체크리스트를 새로 읽습니다.
