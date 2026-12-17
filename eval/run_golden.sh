#!/usr/bin/env bash
# 골든 샘플마다 Claude Code를 헤드리스로 돌려 리포트를 만들고, 형식 검사와 골든 비교를 한다.
#
# 사용법:
#   eval/run_golden.sh                      # examples/ 아래 모든 예제
#   eval/run_golden.sh upbit-lounge
#
# 필요: claude CLI(로그인 또는 ANTHROPIC_API_KEY), python3
# 환경 변수:
#   CLAUDE_MODEL   검토에 쓸 모델 (기본: CLI 기본값)
#   EVAL_TARGET    한 영역만 검토하고 그 영역만 골든과 비교 (예: cb, "cb,cbe"). 지침 보강 테스트용
#   EVAL_OUT       결과 폴더 (기본: eval/out/<시각>)
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SKILL="$ROOT/skills/prd-review"
OUT="${EVAL_OUT:-$ROOT/eval/out/$(date +%Y%m%d-%H%M%S)}"
mkdir -p "$OUT"

if [ "$#" -gt 0 ]; then
  CASES=("$@")
else
  CASES=()
  for d in "$ROOT"/examples/*/; do CASES+=("$(basename "$d")"); done
fi

model_args=()
target_arg=""
report_suffix=""
if [ -n "${EVAL_TARGET:-}" ]; then
  target_arg=" --target ${EVAL_TARGET}"
  report_suffix=".$(echo "$EVAL_TARGET" | tr 'A-Z' 'a-z' | tr -s ', ' '-')"
fi
[ -n "${CLAUDE_MODEL:-}" ] && model_args=(--model "$CLAUDE_MODEL")

status=0
for name in "${CASES[@]}"; do
  src="$ROOT/examples/$name"
  golden="$src/master-prd.gap-report.md"
  work="$(mktemp -d)"
  cp "$src/master-prd.md" "$work/"
  echo "== $name (작업 폴더 $work)"

  # 저장소 밖 빈 폴더에서 플러그인으로 불러와 실제 설치 경로와 같은 조건으로 돌린다.
  (cd "$work" && claude -p "/prd-review-agent:prd-review master-prd.md${target_arg}" \
      --plugin-dir "$ROOT" \
      --permission-mode acceptEdits \
      --allowedTools "Read,Write,Edit,Glob,Grep,Agent,Bash(python3 *)" \
      "${model_args[@]}" \
      --output-format text) > "$OUT/$name.log" 2>&1 || { echo "claude 실행 실패, $OUT/$name.log 확인"; status=1; continue; }

  mkdir -p "$OUT/$name"
  cp -r "$work/." "$OUT/$name/"
  cand="$OUT/$name/master-prd.gap-report${report_suffix}.md"
  if [ ! -f "$cand" ] && [ -n "$report_suffix" ]; then
    # 영역 순서가 다르게 붙었을 수 있다
    for f in "$OUT/$name"/master-prd.gap-report.*.md; do [ -f "$f" ] && cand="$f" && break; done
  fi
  if [ ! -f "$cand" ]; then
    echo "리포트가 만들어지지 않았다. $OUT/$name.log 확인"; status=1; continue
  fi

  python3 "$SKILL/scripts/validate_report.py" "$cand" | tee "$OUT/$name.validate.txt" || status=1
  python3 "$ROOT/eval/compare_report.py" "$golden" "$cand" --json "$OUT/$name.compare.json" \
    | tee "$OUT/$name.compare.md" || status=1
done

echo "결과 폴더: $OUT"
exit $status
