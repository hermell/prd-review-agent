#!/usr/bin/env python3
"""PRD 지문, 답변 파일, 보강본 PRD를 다룬다. 표준 라이브러리만 쓴다.

사용법:
  python3 prd_flow.py snapshot <PRD>            # PRD 지문을 출력하고 사본을 작업 폴더에 남긴다
  python3 prd_flow.py changed <PRD> <리포트>    # 리포트를 쓴 뒤 PRD가 바뀌었는지, 어느 줄이 바뀌었는지 본다
  python3 prd_flow.py archive <PRD> <리포트>    # 새로 검토하기 전에 이전 리포트를 작업 폴더에 보관한다
  python3 prd_flow.py answers <PRD>             # 답변 파일 형식을 검사하고 유효한 답을 보여준다
  python3 prd_flow.py enhance <PRD>             # 원문 그대로 복사한 보강본 초안을 만들고 경로를 출력한다
  python3 prd_flow.py check <PRD> <보강본>      # 원문이 그대로인지, 답이 빠짐없이 들어갔는지 검사한다

종료 코드: 0 문제없음, 1 바뀜 또는 검사 실패, 2 파일 없음, 3 비교할 정보 없음.
작업 폴더는 PRD 옆의 .prd-review/<PRD 이름>/ 이다.
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import re
import shutil
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gap_report import ID_RE, parse_report  # noqa: E402

STATES = ["답변", "가정", "후속 확인"]
ANSWER_HEAD = re.compile(rf"^##\s+(A-\d{{2,}})\s+({ID_RE})(?:\s+(.*))?$")
ANSWER_FIELDS = ["질문", "답", "상태", "검토 범위", "날짜", "PRD 지문"]
ADDED_LINE = re.compile(r"^\s*> \*\*보강 \((답변|가정) (A-\d{2,})\):\*\* \S")
TAIL_HEAD = "## 보강 목록"
BANNER = "> **보강본:** 원문은 그대로 두고 답변을 `보강` 줄로 더했다. `가정`은 승인된 내용이 아니다."


def read_source(path: Path) -> str:
    """BOM과 줄바꿈 방식만 맞춘다. 줄 끝 공백은 마크다운 줄바꿈일 수 있어 남긴다."""
    return path.read_text(encoding="utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")


def read_text(path: Path) -> str:
    """지문과 비교용. BOM, 줄바꿈 방식, 줄 끝 공백 차이는 같은 내용으로 본다."""
    text = read_source(path)
    return "\n".join(line.rstrip() for line in text.split("\n")).strip("\n") + "\n"


def fingerprint(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def work_dir(prd: Path) -> Path:
    return prd.parent / ".prd-review" / prd.stem


def answers_path(prd: Path) -> Path:
    return prd.with_name(f"{prd.stem}.answers.md")


def snapshot(prd: Path) -> str:
    text = read_text(prd)
    fp = fingerprint(text)
    work = work_dir(prd)
    work.mkdir(parents=True, exist_ok=True)
    (work / f"prd-{fp}.md").write_text(text, encoding="utf-8")
    return fp


def changed(prd: Path, report: Path) -> tuple[int, str]:
    old = parse_report(report).header.get("PRD 지문", "")
    text = read_text(prd)
    now = fingerprint(text)
    if not old:
        return 3, "리포트에 PRD 지문이 없어 비교할 수 없다. 버전 표기와 인용문으로 확인한다."
    if old == now:
        return 0, f"PRD 같음 ({now})"
    saved = work_dir(prd) / f"prd-{old}.md"
    if not saved.is_file():
        return 1, f"PRD 바뀜 ({old} → {now}). 이전 사본이 없어 바뀐 줄은 알 수 없다."
    diff = difflib.unified_diff(read_text(saved).split("\n"), text.split("\n"), "이전 PRD", "지금 PRD", n=0, lineterm="")
    return 1, f"PRD 바뀜 ({old} → {now})\n" + "\n".join(diff)


def archive(prd: Path, report: Path) -> Path:
    base = work_dir(prd) / "history"
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    dest, n = base / stamp, 2
    while dest.exists():
        dest, n = base / f"{stamp}-{n}", n + 1
    dest.mkdir(parents=True)
    shutil.copy2(report, dest / report.name)
    return dest / report.name


@dataclass
class Answer:
    key: str
    id: str
    title: str
    line: int
    fields: dict[str, str] = field(default_factory=dict)

    @property
    def state(self) -> str:
        return self.fields.get("상태", "")


def parse_answers(path: Path) -> tuple[list[Answer], list[str]]:
    """(대체된 답까지 모두, 오류)"""
    items: list[Answer] = []
    errors: list[str] = []
    current: Answer | None = None
    for i, line in enumerate(read_text(path).split("\n"), 1):
        m = ANSWER_HEAD.match(line)
        if m:
            current = Answer(m.group(1), m.group(2), (m.group(3) or "").strip(), i)
            items.append(current)
            continue
        if line.startswith("## "):
            errors.append(f"{i}행: 답변 제목은 '## A-01 <질문 ID> <제목>' 형식으로 쓴다")
            current = None
            continue
        fm = re.match(r"^-\s*([^:]+):\s*(.*)$", line)
        if current and fm:
            current.fields[fm.group(1).strip()] = fm.group(2).strip()
        elif not current and re.match(rf"^-\s*{ID_RE}\b", line):
            errors.append(f"{i}행: 이전 형식의 답변이다. 답변 블록으로 옮긴다")
    seen: set[str] = set()
    for a in items:
        where = f"{a.line}행 {a.key}"
        for f in ANSWER_FIELDS:
            if not a.fields.get(f):
                errors.append(f"{where}: '- {f}:' 줄이 없거나 비었다")
        if a.state and a.state not in STATES:
            errors.append(f"{where}: 상태 '{a.state}'는 {STATES} 중 하나가 아니다")
        old = a.fields.get("대체")
        if old:
            if old not in seen:
                errors.append(f"{where}: 대체하는 답 '{old}'이 앞에 없다")
        if a.key in seen:
            errors.append(f"{where}: 답변 번호가 중복된다")
        seen.add(a.key)
    return items, errors


def load_answers(path: Path) -> tuple[list[Answer], list[str]]:
    """(대체되지 않은 유효한 답, 오류)"""
    items, errors = parse_answers(path)
    replaced = {a.fields.get("대체") for a in items}
    return [a for a in items if a.key not in replaced], errors


def mark_generated(prd: Path, out: Path) -> None:
    """이 상태까지는 도구가 만든 것이라고 남긴다. 뒤에 달라지면 사용자가 고친 것으로 본다."""
    work = work_dir(prd)
    work.mkdir(parents=True, exist_ok=True)
    (work / f"{out.name}.sha").write_text(fingerprint(read_source(out)), encoding="utf-8")


def enhance(prd: Path) -> Path:
    """원문 사본을 만든다. 사용자가 손댄 보강본은 덮어쓰지 않고 새 이름을 쓴다."""
    work = work_dir(prd)
    out, n = prd.with_name(f"{prd.stem}.enhanced.md"), 2
    while out.exists():
        mark = work / f"{out.name}.sha"
        if mark.is_file() and mark.read_text(encoding="utf-8").strip() == fingerprint(read_source(out)):
            break
        out, n = prd.with_name(f"{prd.stem}.enhanced.{n}.md"), n + 1
    out.write_text(f"{BANNER}\n\n{read_source(prd).rstrip(chr(10))}\n\n{TAIL_HEAD}\n", encoding="utf-8")
    mark_generated(prd, out)
    return out


def check(prd: Path, enhanced: Path) -> list[str]:
    errors: list[str] = []
    lines = read_source(enhanced).split("\n")
    tails = [i for i, line in enumerate(lines) if line == TAIL_HEAD]
    if not tails:
        return [f"'{TAIL_HEAD}' 절이 없다"]
    body, tail = lines[: tails[-1]], lines[tails[-1] + 1:]
    if body[0] != BANNER:
        errors.append("맨 위 보강본 안내 줄이 없다")
    used: dict[str, str] = {}
    source = read_source(prd).split("\n")
    original = [(i, line) for i, line in enumerate(source) if line.strip()]
    pos = 0
    for n, line in enumerate(body[1:], 2):
        if not line.strip():
            continue
        # 원문 줄을 먼저 맞춘다. 보강본을 다시 보강할 때 원문에 있던 보강 줄도 원문으로 본다
        if pos < len(original) and line == original[pos][1]:
            pos += 1
            continue
        m = ADDED_LINE.match(line)
        if not m:
            want = original[pos][1] if pos < len(original) else "(원문 끝)"
            errors.append(f"{n}행: 원문이 바뀌었다. 더한 내용은 '> **보강 (답변 A-01):** ...' 줄로만 쓴다\n  원문: {want}\n  지금: {line}")
            break
        used[m.group(2)] = m.group(1)
        if 0 < pos < len(original):
            (i, before), (j, after) = original[pos - 1], original[pos]
            if j == i + 1 and before.lstrip().startswith("|") and after.lstrip().startswith("|"):
                errors.append(f"{n}행: 표 중간에 보강 줄이 있다. 표 아래로 옮긴다")
        if body[n - 2].strip() or (n < len(body) and body[n].strip()):
            errors.append(f"{n}행: 보강 줄 위아래에 빈 줄을 둔다")
    else:
        if pos < len(original):
            errors.append(f"원문이 빠졌다: {original[pos][1]}")
    path = answers_path(prd)
    if not path.is_file():
        return errors + [f"답변 파일이 없다: {path}"]
    answers, answer_errors = load_answers(path)
    errors += answer_errors
    listed = {}
    for line in tail:
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 2 and re.fullmatch(r"A-\d{2,}", cells[0]):
            listed[cells[0]] = cells[1]
    for a in answers:
        if a.key not in listed:
            errors.append(f"{a.key}: '{TAIL_HEAD}' 표에 없다")
        elif listed[a.key] != a.state:
            errors.append(f"{a.key}: 표에는 '{listed[a.key]}', 답변 파일에는 '{a.state}'로 적혀 있다")
        if a.state == "후속 확인" and a.key in used:
            errors.append(f"{a.key}: 후속 확인인데 본문에 정해진 내용처럼 들어갔다")
        elif a.state in ("답변", "가정") and used.get(a.key) != a.state:
            errors.append(f"{a.key}: 본문에 '보강 ({a.state} {a.key})' 줄이 없다")
    valid = {a.key for a in answers}
    for key in sorted((set(used) | set(listed)) - valid):
        errors.append(f"{key}: 답변 파일에 없거나 다른 답으로 대체된 번호다")
    return errors


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["snapshot", "changed", "archive", "answers", "enhance", "check"])
    ap.add_argument("prd", type=Path)
    ap.add_argument("other", type=Path, nargs="?", help="리포트 또는 보강본")
    ap.add_argument("--generated", action="store_true",
                    help="check: 방금 만든 보강본일 때만 쓴다. 통과하면 다음에 같은 이름으로 다시 만들 수 있다")
    args = ap.parse_args()
    if args.command in ("changed", "archive", "check") and args.other is None:
        ap.error(f"{args.command}에는 두 번째 파일이 필요하다")
    needed = [args.prd] + ([args.other] if args.other else [])
    if args.command == "answers":
        needed.append(answers_path(args.prd))
    for p in needed:
        if not p.is_file():
            print(f"파일이 없다: {p}", file=sys.stderr)
            return 2
    if args.command == "snapshot":
        print(f"PRD 지문: {snapshot(args.prd)}")
        return 0
    if args.command == "changed":
        code, message = changed(args.prd, args.other)
        print(message)
        return code
    if args.command == "archive":
        print(f"이전 리포트 보관: {archive(args.prd, args.other)}")
        return 0
    if args.command == "enhance":
        print(f"보강본 초안: {enhance(args.prd)}")
        return 0
    if args.command == "answers":
        answers, errors = load_answers(answers_path(args.prd))
        for a in answers:
            print(f"{a.key} {a.id} [{a.state}] {a.title}")
    else:
        errors = check(args.prd, args.other)
        if args.generated and not errors:
            mark_generated(args.prd, args.other)
    for e in errors:
        print(f"오류: {e}")
    print("통과" if not errors else f"실패: 오류 {len(errors)}건")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
