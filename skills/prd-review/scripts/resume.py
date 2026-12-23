#!/usr/bin/env python3
"""끊긴 검토와 인터뷰를 이어서 하도록 진행 상황을 기록하고 알려 준다. 표준 라이브러리만 쓴다.

사용법:
  python3 resume.py status [<PRD 또는 폴더>]     # 이어서 할 일이 있는지 본다
  python3 resume.py review <PRD> [--target cb,cbe] [--ref 참고자료]... [--restart]
                                                 # 검토를 시작하거나 이어서 하고, 남은 영역을 알려 준다
  python3 resume.py review-done <PRD>            # 리포트 검사까지 끝난 뒤 검토를 끝낸다
  python3 resume.py interview <PRD> <리포트> [--stage p0|p1]
        [--skip ID] [--covered ID] [--followup A-03 --question "질문"]
                                                 # 인터뷰를 시작하거나 이어서 하고, 다음 질문을 알려 준다
  python3 resume.py interview-done <PRD> <리포트>

종료 코드: 0 문제없음, 1 PRD나 리포트가 바뀌어 이어서 할 수 없음, 2 입력 오류.
기록은 PRD 옆의 .prd-review/<PRD 이름>/ 에 둔다. 답은 답변 파일에만 저장한다.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gap_report import AREAS, ID_RE, QUESTION_HEAD, load_checklist_ids, parse_report, parse_targets, split_row  # noqa: E402
from prd_flow import answers_path, fingerprint, parse_answers, read_text, snapshot, work_dir  # noqa: E402

SKILL = Path(__file__).resolve().parent.parent
CHECKLISTS = SKILL / "checklists"
OUTPUTS = {"C": "common.md", "UX": "ux.md", "CFE": "cfe.md", "CBE": "cbe.md", "CB": "cb.md"}
STAGES = ["p0", "p1"]
LABELS = {a[0]: a[1] for a in AREAS}


def load(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def save(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def guide_version() -> str:
    """규칙이나 체크리스트가 바뀌면 이전 영역 결과를 섞어 쓰지 않는다."""
    h = hashlib.sha256()
    for f in sorted([*CHECKLISTS.glob("*.md"), *(SKILL / "references").glob("*.md")]):
        h.update(f.name.encode() + read_text(f).encode("utf-8"))
    return h.hexdigest()[:12]


# --- 영역별 검토 ---

def area_complete(path: Path, prefix: str) -> bool:
    """판정 표에 체크리스트 전 항목이 있고 질문이 필요한 판정이 빠짐없이 다뤄졌으면 끝난 것이다."""
    if not path.is_file():
        return False
    section, verdicts, asked, sections = "", {}, set(), set()
    for line in read_text(path).split("\n"):
        if line.startswith("## "):
            section = line[3:].strip()
            sections.add(section)
        m = QUESTION_HEAD.match(line)
        if m:
            asked.add(m.group(2))
        cells = split_row(line)
        if section == "판정" and cells and len(cells) >= 3 and re.fullmatch(ID_RE, cells[0]):
            verdicts[cells[0]] = (cells[1], cells[2])
    # 마지막 절까지 써야 한다. 쓰다 끊긴 파일을 끝난 것으로 보지 않는다
    if "다른 영역과 겹칠 수 있는 질문" not in sections:
        return False
    if not set(load_checklist_ids(CHECKLISTS)[prefix]) <= set(verdicts):
        return False
    return all(verdict and reason for verdict, reason in verdicts.values()) and asked <= set(verdicts)


def review_state(prd: Path) -> tuple[dict, list[str], list[str]] | None:
    run = load(work_dir(prd) / "review.json")
    if not run or run.get("done"):
        return None
    finished = [p for p in run["targets"] if area_complete(work_dir(prd) / OUTPUTS[p], p)]
    return run, finished, [p for p in run["targets"] if p not in finished]


def ref_note(run: dict) -> str:
    paths = [r["path"] for r in run.get("refs", [])]
    return " / 참고자료 " + ", ".join(paths) if paths else ""


def start_review(prd: Path, targets: list[str], refs: list[Path], restart: bool) -> tuple[bool, list[str], list[str], str]:
    """(이어서 하는지, 끝난 영역, 남은 영역, 새로 시작한 이유)"""
    work = work_dir(prd)
    old = load(work / "review.json")
    if old and not old.get("done") and not restart and not refs:
        # 새 대화에서 이어서 할 때는 참고자료를 다시 지정하지 않아도 처음 것을 쓴다
        refs = [Path(r["path"]) for r in old.get("refs", [])]
    now = {
        "prd": snapshot(prd), "guide": guide_version(), "targets": targets,
        "refs": sorted(({"path": str(p.resolve()), "hash": hashlib.sha256(p.read_bytes()).hexdigest()[:12]}
                        for p in refs if p.is_file()), key=lambda r: r["path"]),
    }
    reason = ""
    if old and not old.get("done") and not restart:
        names = {"prd": "PRD가 바뀜", "guide": "검토 지침이 바뀜", "targets": "대상 영역이 다름", "refs": "참고자료가 다름"}
        reason = ", ".join(text for key, text in names.items() if old.get(key) != now[key])
        if not reason:
            _, finished, left = review_state(prd)
            return True, finished, left, ""
    # 이전 결과가 새 검토에 섞이지 않도록 옮겨 둔다
    stale = [work / name for name in OUTPUTS.values() if (work / name).is_file()]
    if stale:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        dest, n = work / "history" / f"{stamp}-areas", 2
        while dest.exists():
            dest, n = work / "history" / f"{stamp}-areas-{n}", n + 1
        dest.mkdir(parents=True)
        for f in stale:
            f.replace(dest / f.name)
    # 질문 목록이 새로 만들어지므로 이전 리포트의 인터뷰 기록은 쓰지 않는다. 답은 답변 파일에 남아 있다
    suffix = "" if len(targets) == len(AREAS) else "." + "-".join(p.lower() for p in targets)
    for stage in STAGES:
        path = interview_path(prd, Path(f"{prd.stem}.gap-report{suffix}.md"), stage)
        state = load(path)
        if state:
            save(path, {**state, "done": True})
    save(work / "review.json", {**now, "done": False})
    return False, [], list(targets), reason


# --- 인터뷰 ---

def interview_path(prd: Path, report: Path, stage: str) -> Path:
    return work_dir(prd) / f"interview.{report.stem}.{stage}.json"


def active_stage(prd: Path, report: Path, now: str) -> str:
    """이어서 할 단계. 남은 질문이 있는 단계가 먼저고, 없으면 건너뛴 질문이 있는 단계다."""
    found = []
    for stage in STAGES:
        state = load(interview_path(prd, report, stage))
        if state and state.get("prd") == now and not state.get("done"):
            p = progress(prd, state)
            found.append((0 if p["left"] or p["followup"] else 1 if p["skipped"] else 2, stage))
    return min(found)[1] if found else "p0"


def norm(text: str) -> str:
    return re.sub(r"\s+", "", text)


def interview_items(report: Path, stage: str) -> list[dict]:
    qs = parse_report(report).questions
    p0 = {q.id for q in qs if q.priority == "P0"}
    first = []
    for q in qs:
        ahead = set(re.findall(ID_RE, q.fields.get("순서 예외", "").split("—")[0]))
        if q.priority == "P0" or ahead & p0:
            first.append(q)
    chosen = first if stage == "p0" else [q for q in qs if q.priority == "P1" and q not in first]
    return [{"id": q.id, "title": q.title, "question": q.fields.get("질문", "")} for q in chosen]


def progress(prd: Path, state: dict) -> dict:
    path = answers_path(prd)
    answers = parse_answers(path)[0] if path.is_file() else []
    # 추가 ID는 검토마다 다른 질문일 수 있어 ID만으로 맞추지 않는다
    texts = {norm(a.fields.get("질문", "")) for a in answers if a.fields.get("답")}
    texts.discard("")
    done, skipped, left = [], [], []
    for n, item in enumerate(state["items"], 1):
        entry = {**item, "n": n}
        key = norm(item["question"])
        if key in texts or key in state["covered"]:
            done.append(entry)
        elif key in state["skipped"]:
            skipped.append(entry)
        else:
            left.append(entry)
    follow = state.get("followup")
    if follow and any(a.fields.get("꼬리 질문") == follow["origin"] for a in answers):
        follow = None
    return {"total": len(state["items"]), "done": done, "skipped": skipped, "left": left, "followup": follow}


def interview(prd: Path, report: Path, stage: str | None = None, skip: str | None = None,
              covered: str | None = None, followup: tuple[str, str] | None = None) -> tuple[bool, dict, dict]:
    """(이어서 하는지, 저장된 상태, 진행 상황). PRD가 리포트와 다르면 ValueError."""
    now = fingerprint(read_text(prd))
    if parse_report(report).header.get("PRD 지문") != now:
        raise ValueError("리포트를 쓴 뒤 PRD가 바뀌었거나 리포트에 PRD 지문이 없다. prd_flow.py changed로 확인한다")
    stage = stage or active_stage(prd, report, now)
    path = interview_path(prd, report, stage)
    state = load(path)
    current = interview_items(report, stage)
    resumed = bool(state and state.get("prd") == now and not state.get("done"))
    if resumed:
        # 재검토로 리포트가 바뀌었으면 맞춘다. 답하지 않은 질문의 문구가 바뀌었으면 그 자리에서 바꾸고,
        # 답한 질문의 남은 부분을 묻는 꼬리 질문은 ID가 같아도 새 질문이므로 뒤에 더한다
        texts, known = {norm(i["question"]) for i in current}, {norm(i["question"]) for i in state["items"]}
        answered = {norm(e["question"]) for e in progress(prd, state)["done"]}
        fresh = [i for i in current if norm(i["question"]) not in known]
        for n, item in enumerate(state["items"]):
            key = norm(item["question"])
            if key in texts or key in answered:
                continue
            new = next((i for i in fresh if i["id"] == item["id"]), None)
            if new:
                state["items"][n] = new
                fresh.remove(new)
                state["skipped"] = [norm(new["question"]) if k == key else k for k in state["skipped"]]
            else:
                state["covered"].append(key)
        state["items"] += fresh
    else:
        state = {"prd": now, "report": report.name, "stage": stage, "skipped": [], "covered": [], "followup": None, "done": False}
        state["items"] = current
        # 이미 답한 질문은 빼고 시작해야 총 개수가 실제로 물을 개수와 같다
        done = {norm(e["question"]) for e in progress(prd, state)["done"]}
        state["items"] = [i for i in state["items"] if norm(i["question"]) not in done]
    for value, key in ((skip, "skipped"), (covered, "covered")):
        if value:
            p = progress(prd, state)
            item = next((e for e in p["left"] + p["skipped"] if e["id"] == value), None)
            if item is None:
                raise KeyError(f"이 인터뷰에 남아 있지 않은 질문이다: {value}")
            if norm(item["question"]) not in state[key]:
                state[key].append(norm(item["question"]))
    if followup:
        state["followup"] = {"origin": followup[0], "question": followup[1]}
    save(path, state)
    return resumed, state, progress(prd, state)


def describe(p: dict) -> str:
    lines = [f"총 {p['total']}개, 답함 {len(p['done'])}, 건너뜀 {len(p['skipped'])}, 남음 {len(p['left'])}"]
    if p["followup"]:
        lines.append(f"답을 못 받은 꼬리 질문 ({p['followup']['origin']}): {p['followup']['question']}")
    following = p["left"] or p["skipped"]
    if following:
        q = following[0]
        note = "" if p["left"] else " (앞에서 건너뛴 질문)"
        lines.append(f"다음: 질문 {q['n']}/{p['total']} {q['id']} {q['title']}{note}")
    elif not p["followup"]:
        lines.append("다음: 없음. 이 단계의 질문이 끝났다")
    return "\n".join(lines)


# --- 전체 상황 ---

def find_prds(where: Path) -> list[Path]:
    if where.is_file():
        return [where]
    found = []
    base = len(where.resolve().parts)
    for root, dirs, files in os.walk(where):
        folder = Path(root)
        if ".prd-review" in dirs:
            names = {p.name for p in (folder / ".prd-review").iterdir() if p.is_dir()}
            found += [folder / f for f in sorted(files) if Path(f).stem in names]
        deep = len(folder.resolve().parts) - base >= 5
        dirs[:] = [] if deep else sorted(d for d in dirs if not d.startswith(".") and d != "node_modules")
    return found


def status(prd: Path) -> list[str]:
    out = []
    now = fingerprint(read_text(prd))
    review = review_state(prd)
    if review:
        run, finished, left = review
        if run["prd"] != now:
            out.append("검토: 도중에 멈췄고 그 뒤 PRD가 바뀌어 처음부터 다시 해야 한다")
        else:
            # 전체 검토에 --target을 붙이면 리포트 파일 이름이 달라지므로 일부 영역일 때만 보여 준다
            full = len(run["targets"]) == len(AREAS)
            target = "전체 영역" if full else "--target " + ",".join(p.lower() for p in run["targets"])
            done = ", ".join(LABELS[p] for p in finished) or "없음"
            rest = ", ".join(LABELS[p] for p in left) or "없음, 결과를 합치는 단계부터"
            out.append(f"검토({target}): 끝난 영역 {done} / 남은 영역 {rest}" + ref_note(run))
    for path in sorted(work_dir(prd).glob("interview.*.json")):
        state = load(path)
        if not state or state.get("done"):
            continue
        if state["prd"] != now:
            out.append(f"인터뷰({state['report']}): PRD가 바뀌어 다시 검토한 뒤 이어서 할 수 있다. 받은 답은 남아 있다")
        elif not (prd.parent / state["report"]).is_file():
            out.append(f"인터뷰({state['report']}): 리포트 파일이 없다. 받은 답은 남아 있다")
        else:
            out.append(f"인터뷰({state['report']}, {state['stage'].upper()}): " + describe(progress(prd, state)).replace("\n", " / "))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["status", "review", "review-done", "interview", "interview-done"])
    ap.add_argument("prd", type=Path, nargs="?", default=Path("."))
    ap.add_argument("report", type=Path, nargs="?")
    ap.add_argument("--target")
    ap.add_argument("--ref", type=Path, action="append", default=[])
    ap.add_argument("--restart", action="store_true")
    ap.add_argument("--stage", choices=["p0", "p1"])
    ap.add_argument("--skip")
    ap.add_argument("--covered")
    ap.add_argument("--followup")
    ap.add_argument("--question")
    args = ap.parse_args()
    if bool(args.followup) != bool(args.question):
        ap.error("--followup과 --question은 함께 쓴다")

    if args.command == "status":
        if not args.prd.exists():
            print(f"파일이 없다: {args.prd}", file=sys.stderr)
            return 2
        lines = [(prd, line) for prd in find_prds(args.prd) for line in status(prd)]
        for prd, line in lines:
            print(f"{prd}: {line}")
        if not lines:
            print("이어서 할 검토나 인터뷰가 없다")
        return 0

    needed = [args.prd, *args.ref]
    if args.command.startswith("interview"):
        if args.report is None:
            ap.error("리포트 경로가 필요하다")
        needed.append(args.report)
    for p in needed:
        if not p.is_file():
            print(f"파일이 없다: {p}", file=sys.stderr)
            return 2

    if args.command == "review":
        try:
            targets = parse_targets(args.target)
        except ValueError as e:
            print(e, file=sys.stderr)
            return 2
        resumed, finished, left, reason = start_review(args.prd, targets, args.ref, args.restart)
        print("이어서 검토" if resumed else "새 검토" + (f" ({reason})" if reason else ""))
        print(f"PRD 지문: {fingerprint(read_text(args.prd))}")
        print("끝난 영역: " + (", ".join(LABELS[p] for p in finished) or "없음"))
        print("남은 영역: " + (", ".join(LABELS[p] for p in left) or "없음. 병합부터 한다"))
        refs = [r["path"] for r in load(work_dir(args.prd) / "review.json")["refs"]]
        if refs:
            print("참고자료: " + ", ".join(refs))
        return 0

    if args.command == "review-done":
        path = work_dir(args.prd) / "review.json"
        state = review_state(args.prd)
        if not state:
            print("진행 중인 검토가 없다", file=sys.stderr)
            return 2
        if state[2]:
            print("아직 남은 영역이 있다: " + ", ".join(LABELS[p] for p in state[2]))
            return 1
        save(path, {**state[0], "done": True})
        print("검토를 끝냈다")
        return 0
    if args.command == "interview-done":
        kept = 0
        for stage in STAGES:
            path = interview_path(args.prd, args.report, stage)
            state = load(path)
            if state and not state.get("done"):
                p = progress(args.prd, state)
                rest = len(p["left"]) + len(p["skipped"]) + bool(p["followup"])
                kept += rest
                if not rest:
                    save(path, {**state, "done": True})
        print(f"답하지 않은 질문 {kept}개는 다음에 이어서 할 수 있게 남겼다" if kept else "인터뷰를 끝냈다")
        return 0

    try:
        followup = (args.followup, args.question) if args.followup else None
        resumed, state, p = interview(args.prd, args.report, args.stage, args.skip, args.covered, followup)
    except ValueError as e:
        print(e)
        return 1
    except KeyError as e:
        print(e.args[0], file=sys.stderr)
        return 2
    print(("이어서 인터뷰" if resumed else "새 인터뷰") + f" ({state['stage'].upper()})")
    print(describe(p))
    return 0


if __name__ == "__main__":
    sys.exit(main())
