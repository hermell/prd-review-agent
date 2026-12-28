# prd-review-agent

마스터 PRD를 읽고, 개발설계서를 쓰기 전에 영역별로 부족한 정보를 질문 목록으로 돌려주는 Claude Code 플러그인입니다. 핵심 스킬은 Agent Skills 형식이라 Codex, Gemini CLI, GitHub Copilot, Cursor 같은 다른 AI 클라이언트에도 설치할 수 있습니다.

대상 영역은 UX/디자인, 채널 프론트엔드(CFE), 채널 백엔드(CBE), 백엔드(코어뱅킹: 계정계와 MSA)입니다.

## 설치

Claude Code 세션에서:

```
/plugin marketplace add hermell/prd-review-agent
/plugin install prd-review-agent@prd-review-agent
```

터미널에서는 `claude plugin marketplace add hermell/prd-review-agent` 후 `claude plugin install prd-review-agent@prd-review-agent`.

이 저장소를 직접 열면 `.claude/`가 `skills/`, `agents/`를 가리키므로 설치 없이 `/prd-review`로 바로 쓸 수 있습니다.

### 다른 AI 클라이언트에 설치

`skills/prd-review/` 폴더는 여러 AI 클라이언트가 함께 쓰는 [Agent Skills](https://agentskills.io) 형식(`SKILL.md` + 부속 파일)이라 Codex, Gemini CLI, GitHub Copilot, Cursor 등에서도 쓸 수 있습니다. 먼저 차이점을 알아 두세요.

- 영역별 서브에이전트 5개(`agents/`)는 Claude Code 전용입니다. 다른 클라이언트에서는 에이전트 하나가 공통, UX, CFE, CBE, 코어뱅킹을 차례로 검토합니다. 리포트 형식은 같고 시간이 더 걸립니다.
- 검사 스크립트를 쓰려면 `python3`가 있어야 합니다. 없으면 검사를 건너뛰었다고 알려 줍니다.
- 폴더 이름은 `prd-review` 그대로 두세요. 몇몇 클라이언트는 폴더 이름과 `SKILL.md`의 `name`이 같아야 읽습니다.

**한 줄 설치 (클라이언트 공통, Node.js 22.20 이상)**

[skills CLI](https://github.com/vercel-labs/skills)가 클라이언트별 폴더에 맞춰 넣어 줍니다. 기본은 현재 프로젝트에 설치하고, `-g`를 붙이면 내 계정 전체에 설치합니다.

```
npx skills add hermell/prd-review-agent --skill prd-review -a codex
npx skills add hermell/prd-review-agent --skill prd-review -a gemini-cli -a github-copilot -a cursor
```

**클라이언트별 설치**

직접 복사할 때는 저장소의 `skills/prd-review/` 폴더를 통째로 아래 위치에 넣습니다.

```
git clone https://github.com/hermell/prd-review-agent.git /tmp/prd-review-agent
mkdir -p .agents/skills
cp -r /tmp/prd-review-agent/skills/prd-review .agents/skills/
```

| 클라이언트 | 프로젝트 폴더 | 내 계정 전체 | 다른 설치 방법 | 실행 |
| --- | --- | --- | --- | --- |
| OpenAI Codex (CLI, IDE) | `.agents/skills/` | `~/.agents/skills/` | Codex 안에서 `$skill-installer`에게 이 저장소의 `skills/prd-review` 설치를 요청 | `$prd-review docs/master-prd.md` 또는 `/skills`에서 선택 |
| Gemini CLI | `.gemini/skills/` 또는 `.agents/skills/` | `~/.gemini/skills/` 또는 `~/.agents/skills/` | 클론 후 `gemini skills link /tmp/prd-review-agent/skills/prd-review` | "docs/master-prd.md 설계 착수 전에 검토해줘" (활성화 허락 요청이 뜨면 승인) |
| GitHub Copilot (VS Code, CLI, 클라우드 에이전트) | `.github/skills/`, `.agents/skills/`, `.claude/skills/` | `~/.copilot/skills/` 또는 `~/.agents/skills/` | `gh skill install hermell/prd-review-agent prd-review` (GitHub CLI 2.90 이상) | 채팅에서 `/prd-review docs/master-prd.md` |
| Cursor | `.agents/skills/` 또는 `.cursor/skills/` (`.claude/skills/`도 읽음) | `~/.agents/skills/` 또는 `~/.cursor/skills/` | | Agent 채팅에서 `/prd-review` |
| Claude 앱 (claude.ai, Claude Desktop) | | | `skills/prd-review` 폴더를 `prd-review.zip`으로 압축해 업로드. 사이드바 Plugins(또는 Customize > Skills)에서 업로드하고, 설정에서 코드 실행과 파일 만들기를 켜 둬야 합니다 | PRD 파일을 올리고 "설계 착수 전에 검토해줘" |

압축 파일은 `cd skills && zip -r ../prd-review.zip prd-review`로 만듭니다.

이 저장소를 Copilot이나 Cursor로 직접 열면 `.claude/skills/`를 읽으므로 따로 설치하지 않아도 됩니다. 클라이언트마다 폴더 위치와 명령이 자주 바뀌니, 안 잡히면 각 클라이언트의 Agent Skills 문서를 확인하세요.

## 사용법

```
/prd-review-agent:prd-review docs/master-prd.md
```

"docs/master-prd.md 설계 착수 전에 검토해줘"처럼 말로 요청해도 스킬이 실행됩니다.

1. 공통, UX, CFE, CBE, 코어뱅킹 서브에이전트 다섯이 동시에 체크리스트를 판정합니다. 중간 결과는 `docs/.prd-review/master-prd/`에 남습니다.
2. 결과를 합치면서 영역 간 중복 질문을 한 곳으로 모으고 우선순위(P0/P1/P2)를 정리합니다.
3. `docs/master-prd.gap-report.md`를 쓰고, 검사 스크립트로 형식과 건수를 확인합니다.
4. 답변을 받은 뒤 `/prd-review-agent:prd-review docs/master-prd.md --answers answers.md` 또는 "답변 반영해서 다시 검토해줘"라고 하면 답이 온 항목만 다시 판정합니다.
5. 답이 하나라도 있으면 답을 더한 PRD 사본 `docs/master-prd.enhanced.md`를 만듭니다. 원본 PRD는 고치지 않고, 더한 줄마다 `보강 (답변 A-01)` 또는 `보강 (가정 A-02)`를 붙입니다. 아직 정하지 못한 것은 끝의 `보강 목록`에만 적습니다. 직접 고친 보강본은 덮어쓰지 않습니다.

답변은 어느 영역을 검토하든 `docs/master-prd.answers.md` 한 곳에 모입니다. `--target cbe`로 답한 내용은 전체 검토나 다른 영역 검토에서 다시 묻지 않습니다. PRD가 바뀌면 바뀐 줄을 찾아 다시 검토하고, 확인이 필요한 답만 한 번에 모아 묻습니다. 이전 리포트는 `.prd-review/` 안에 보관합니다.

### 한 영역만 검토하기 (`--target`)

질문이 너무 많을 때나 영역별 지침(체크리스트, 서브에이전트)을 보강하며 테스트할 때는 영역을 지정합니다.

```
/prd-review-agent:prd-review docs/master-prd.md --target cb
```

- 값: `c`(공통), `ux`(UX/디자인), `cfe`(채널 프론트엔드), `cbe`(채널 백엔드), `cb`(코어뱅킹). `--target:cb`, `--target=cb,cbe`도 됩니다.
- 그 영역 서브에이전트만 실행하고, 리포트는 `docs/master-prd.gap-report.cb.md`에 따로 씁니다. 전체 리포트는 그대로 둡니다.
- 전체 검토에서는 공통으로 넘기던 질문(예: 영업일, 수수료)도, 공통을 함께 검토하지 않으면 코어뱅킹 질문으로 직접 묻습니다.
- `--interview`, `--answers`와 같이 쓰면 그 영역 리포트로 인터뷰하고 재검토합니다.

리포트의 질문 제목 끝에는 `(3/24)`처럼 순번과 총 개수가 붙고, 인터뷰 모드는 질문마다 `질문 3/24`를 보여줍니다.

### 이어하기

창이 닫혔거나 "그만"으로 멈췄으면 같은 폴더에서 "이어서 해줘"라고 하세요. PRD 경로는 몰라도 됩니다. 명령으로는 `/prd-review-agent:prd-review --resume`입니다.

- 인터뷰는 남은 질문부터 처음 번호 그대로 이어집니다. "건너뛰기"한 질문은 마지막에 다시 묻습니다.
- 영역별 검토는 끝난 영역을 다시 돌리지 않고 남은 영역만 검토합니다.
- 그 사이 PRD가 바뀌었으면 먼저 다시 검토합니다. 받은 답은 남아 있습니다.
- 지금까지 답한 것만으로 보강본을 만들려면 "답변 반영해줘"라고 하세요.

### 현업 작성자를 위한 질문 방식

PRD는 IT 지식이 없는 현업 부서가 쓴다고 보고 질문을 나눕니다.

- 현업 질문: 범위, 대상 고객, 업무 정책, 고객 화면, 동의, 목표처럼 현업이 정할 것만 묻습니다. 질문마다 쉬운 말로 쓴 선택지와 추천안이 붙고, "모르겠음"을 고르면 그 질문은 닫힙니다. 근거 있는 추천안은 가정(승인 아님)으로 채택하고, 근거가 없으면 담당자 후속 확인으로 남깁니다.
- 질문이 끝나는 기준: 질문 목록은 첫 검토에서 고정하고, 답변 때문에 생기는 꼬리 질문은 원래 질문당 1개까지만 묻습니다. 인터뷰는 P0를 한 바퀴 돌면 끝나고, P1은 원할 때만 이어서 하며, P2는 묻지 않습니다. 가정은 마지막에 한 번만 모아서 확인합니다.
- 설계 위임: API, 인증 토큰, 타임아웃, 트랜잭션, 배치 같은 기술 설계는 현업에게 묻지 않습니다. 리포트의 `설계팀 확인 목록`으로 모아 CBE, 코어뱅킹 설계팀이 공통 API 카탈로그와 공통 SDD를 쓸 때 씁니다.
- 체크리스트의 `질문 대상` 칸(현업/설계)이 이 구분의 기본값입니다.
- CBE는 업무 자체 처리, 데이터 관리, 통합관리자, 기존 전문·공통 기능 재사용, 업무 완료 기준을 포함해 17개 항목을 검토합니다. 17개 질문을 반드시 하는 것이 아니라 확인된 내용은 생략하고 기술 판단은 설계팀에 인계합니다.
- 관련 PRD, 운영 가이드, 제휴사 연계 설계서·API 명세가 있다면 요청에 열람 허용 파일 경로를 함께 지정할 수 있습니다. CBE는 제공된 근거를 먼저 대조하고 자료가 부족하면 확보 가능 여부만 현업에 묻습니다.
- CBE는 PRD와 참고자료를 먼저 검토한 뒤 관련 [업무 인터뷰 Knowledge](skills/prd-review/references/cbe-interview-knowledge.md)만 참조합니다. 12개 패턴은 질문 후보이며 특정 기관의 정책이 아닙니다. 기존 조건으로 답할 수 없는 독립적인 업무 누락·모순과 인터뷰 중 발견한 후속 결정도 꼬리 질문 한도 안에서 묻습니다. CBE Knowledge가 없으면 체크리스트로 계속 진행합니다.
- CBE만 테스트하려면 `--target cbe --interview`를 사용하세요. 이전 보고서 재개 전 PRD 판본, 대상 영역, 질문 및 지침 판본을 대조합니다. PRD 판본이 같으면 이전 답변을 자동으로 적용하고, 바뀌었으면 확인이 필요한 답변만 한 번에 모아 묻습니다. 버전 비교 테스트에는 답변 파일이 없는 새 사본 폴더를 사용합니다.
- 인터뷰 모드: `/prd-review-agent:prd-review docs/master-prd.md --interview` 또는 "하나씩 물어봐줘"라고 하면 질문을 하나씩 보여주고, 답을 `docs/master-prd.answers.md`에 저장한 뒤 리포트를 다시 판정하고 보강본 PRD를 만듭니다.

## 구성

```
.claude-plugin/
  plugin.json            플러그인 정의
  marketplace.json       이 저장소를 마켓플레이스로 등록
skills/prd-review/       /prd-review 스킬 (실행 순서와 병합 규칙)
  SKILL.md
  references/review-rules.md   판정, 질문, 우선순위, 중복 규칙 (모든 서브에이전트 공유)
  references/cbe-interview-knowledge.md  CBE 조건부 업무 질문 패턴 (선택 참조)
  checklists/            영역별 필수 정보 체크리스트
  templates/gap-report.md      리포트 형식
  scripts/validate_report.py   리포트 형식, 전 항목 판정, 요약 건수, 질문 순번 검사
  references/answers-and-enhanced-prd.md  답변 파일과 보강본 PRD 형식
  scripts/prd_flow.py          PRD 변경 확인, 답변 파일 검사, 보강본 만들기와 원문 보존 검사
  scripts/resume.py            끊긴 검토와 인터뷰의 진행 상황 기록, 이어하기
  scripts/number_questions.py  질문 제목 끝에 순번 (n/N) 붙이기
agents/                  영역별 검토 서브에이전트 5개
  common-reviewer.md  ux-reviewer.md  cfe-reviewer.md  cbe-reviewer.md  cb-reviewer.md
examples/                골든 샘플 (PRD와 기대 리포트)
  upbit-lounge/                  업비트 라운지 (Confluence MFS PRD, 현업 질문 45건, 설계 위임 24건)
eval/
  run_golden.sh          골든 샘플로 에이전트 실행, 검사, 비교
  compare_report.py      골든 대비 판정 일치율, P0/P1 재현율, 우선순위 일치율
.github/workflows/check.yml    PR마다 정적 검사, 수동 실행 시 골든 평가
```

## 평가

리포트 하나 검사:

```
python3 skills/prd-review/scripts/validate_report.py docs/master-prd.gap-report.md
```

골든 샘플로 에이전트 전체 평가 (claude CLI 로그인 필요):

```
eval/run_golden.sh
```

한 영역만 평가하려면 `EVAL_TARGET=cb eval/run_golden.sh`처럼 영역을 줍니다. 골든 리포트(전체)에서 그 영역 항목만 골라 비교합니다.

기본 통과 기준은 P0 재현율 80%, 갭 일치율 80%입니다. `compare_report.py`의 `--min-p0-recall`, `--min-gap-agreement`로 바꿀 수 있습니다. GitHub Actions에서 돌리려면 저장소 시크릿에 `ANTHROPIC_API_KEY`를 넣고 check 워크플로를 `run_golden`을 켜고 수동 실행합니다.

골든 샘플을 늘리려면 `examples/<이름>/`에 `master-prd.md`와 검토를 마친 `master-prd.gap-report.md`를 넣으면 됩니다. 기대 리포트는 검사 스크립트를 통과해야 합니다.

## 체크리스트 고치기

항목을 추가하거나 우선순위를 바꾸려면 `skills/prd-review/checklists/`의 표만 고치면 됩니다. 검사 스크립트와 서브에이전트가 실행할 때마다 새로 읽습니다. 체크리스트를 바꾸면 골든 리포트의 판정 상세에도 해당 ID를 넣어야 CI가 통과합니다.
