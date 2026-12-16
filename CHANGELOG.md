# 변경 이력

## 0.3.0 (2026-12-16)

- 영역 이름 변경: 프론트엔드의 백엔드(BFF) → 채널 백엔드(CBE), 프론트엔드(FE) → 채널 프론트엔드(CFE)
  - 서브에이전트: `bff-reviewer` → `cbe-reviewer`, `fe-reviewer` → `cfe-reviewer`
  - 체크리스트: `bff.md` → `channel-backend.md`, `frontend.md` → `channel-frontend.md`
  - 질문 ID: `BFF-NN` → `CBE-NN`, `FE-NN` → `CFE-NN` (`-추가-NN` 포함)
  - 리포트 요약 표 행과 절 제목: `채널 프론트엔드(CFE)`, `채널 백엔드(CBE)`, `## 채널 프론트엔드 질문`, `## 채널 백엔드 질문`
- 0.2.x로 만든 리포트는 새 검사 스크립트를 통과하지 않는다. 다시 검토하거나 ID와 절 제목을 위 규칙대로 바꾼다.

## 0.2.0

- Claude Code 플러그인, 영역별 서브에이전트 5개, 골든 평가 하네스, 현업 유도질문과 설계 위임, 다른 AI 클라이언트 설치 안내
