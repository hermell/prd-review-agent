"""갭 리포트와 체크리스트를 읽는 공용 파서. 표준 라이브러리만 쓴다."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

# 요약 표의 행 이름, 질문 절 제목, ID 접두어
AREAS = [
    ("C", "공통(C)", "공통 질문", "common.md"),
    ("UX", "UX/디자인(UX)", "UX/디자인 질문", "ux-design.md"),
    ("CFE", "채널 프론트엔드(CFE)", "채널 프론트엔드 질문", "channel-frontend.md"),
    ("CBE", "채널 백엔드(CBE)", "채널 백엔드 질문", "channel-backend.md"),
    ("CB", "코어뱅킹(CB)", "코어뱅킹 질문", "core-banking.md"),
]
PREFIXES = [a[0] for a in AREAS]
VERDICTS = ["충족", "부분", "누락", "설계 위임", "해당 없음", "추가"]
SUMMARY_COLS = ["충족", "부분", "누락", "설계 위임", "해당 없음", "P0", "P1", "P2"]
REQUIRED_FIELDS = ["질문", "선택지", "추천", "왜 필요한가", "PRD 근거", "담당"]
DESIGN_SECTION = "설계팀 확인 목록"
# 닫았지만 확정되지 않은 결정 (모르겠음 답변, 꼬리 질문 한도를 넘은 것)
CLOSED_SECTION = "가정과 후속 확인 목록"
CLOSED_KINDS = ["가정", "후속 확인"]

ID_RE = r"(?:C|UX|CFE|CBE|CB)-(?:\d{2}|추가-\d{2})"
QUESTION_HEAD = re.compile(rf"^###\s+\[(P[0-2])\]\s+({ID_RE})(?:\s+(.*))?$")
# 질문 제목 끝의 순번 "(3/24)"
QUESTION_SEQ = re.compile(r"\s*\((\d+)/(\d+)\)\s*$")

# --target 값으로 받는 영역 이름 -> ID 접두어
TARGET_ALIASES = {
    "c": "C", "common": "C", "공통": "C",
    "ux": "UX", "design": "UX", "디자인": "UX",
    "cfe": "CFE", "fe": "CFE", "프론트": "CFE", "프론트엔드": "CFE",
    "cbe": "CBE", "bff": "CBE", "채널백엔드": "CBE",
    "cb": "CB", "core": "CB", "코어뱅킹": "CB", "코어": "CB",
}
TABLE_ROW = re.compile(r"^\|(.+)\|\s*$")


def prefix_of(item_id: str) -> str:
    return item_id.split("-", 1)[0]


def is_added(item_id: str) -> bool:
    return "-추가-" in item_id


def parse_targets(text: str | None) -> list[str]:
    """'cb', 'CB, CBE', '코어뱅킹(CB)', '전체' 같은 값을 AREAS 순서의 접두어 목록으로 바꾼다.

    비었거나 '전체'면 모든 영역. 모르는 이름이 있으면 ValueError.
    """
    if not text or text.strip() in ("전체", "all", "ALL"):
        return list(PREFIXES)
    found: set[str] = set()
    # '채널 프론트엔드(CFE)'처럼 띄어 쓴 이름은 괄호 안 접두어만 남긴다
    text = re.sub(r"[^,/·()]*\(([A-Za-z]+)\)", r" \1 ", text)
    for token in re.split(r"[,\s/·]+", text.strip()):
        if not token:
            continue
        key = token.lower()
        if key not in TARGET_ALIASES:
            raise ValueError(f"알 수 없는 영역 '{token}'. 쓸 수 있는 값: c, ux, cfe, cbe, cb")
        found.add(TARGET_ALIASES[key])
    return [p for p in PREFIXES if p in found]


@dataclass
class Question:
    priority: str
    id: str
    title: str
    section: str
    fields: dict[str, str] = field(default_factory=dict)
    line: int = 0
    seq: tuple[int, int] | None = None  # 제목 끝 "(n/N)"


@dataclass
class Report:
    path: Path
    header: dict[str, str] = field(default_factory=dict)
    summary: dict[str, dict[str, int | None]] = field(default_factory=dict)
    summary_raw: dict[str, list[str]] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    questions: list[Question] = field(default_factory=list)
    verdicts: dict[str, tuple[str, str]] = field(default_factory=dict)
    duplicate_verdicts: list[str] = field(default_factory=list)
    malformed_questions: list[int] = field(default_factory=list)
    malformed_rows: list[int] = field(default_factory=list)
    duplicate_summary: list[str] = field(default_factory=list)
    design_items: dict[str, list[str]] = field(default_factory=dict)
    closed_items: list[tuple[int, list[str]]] = field(default_factory=list)  # (행 번호, 칸 목록)
    sections: list[str] = field(default_factory=list)

    @property
    def targets(self) -> list[str]:
        """머리말 '- 대상 영역:' 줄의 영역. 줄이 없으면 전체."""
        return parse_targets(self.header.get("대상 영역"))


def split_row(line: str) -> list[str] | None:
    m = TABLE_ROW.match(line.strip())
    if not m:
        return None
    return [c.strip() for c in m.group(1).split("|")]


def load_checklist_targets(checklist_dir: Path) -> dict[str, str]:
    """{ID: 질문 대상(현업/설계)}. 질문 대상 칸이 없으면 비어 있다."""
    result: dict[str, str] = {}
    for prefix, _, _, filename in AREAS:
        for line in (checklist_dir / filename).read_text(encoding="utf-8").splitlines():
            cells = split_row(line)
            if cells and re.fullmatch(ID_RE, cells[0]) and len(cells) >= 5 and cells[-2] in ("현업", "설계"):
                result[cells[0]] = cells[-2]
    return result


def load_checklist_ids(checklist_dir: Path) -> dict[str, dict[str, str]]:
    """{접두어: {ID: 기본 우선순위}}"""
    result: dict[str, dict[str, str]] = {}
    for prefix, _, _, filename in AREAS:
        ids: dict[str, str] = {}
        for line in (checklist_dir / filename).read_text(encoding="utf-8").splitlines():
            cells = split_row(line)
            if cells and re.fullmatch(ID_RE, cells[0]) and prefix_of(cells[0]) == prefix:
                ids[cells[0]] = cells[-1]
        result[prefix] = ids
    return result


def parse_report(path: Path) -> Report:
    rep = Report(path=path)
    lines = path.read_text(encoding="utf-8").splitlines()
    section = ""
    current: Question | None = None
    for i, raw in enumerate(lines, 1):
        line = raw.rstrip()
        if line.startswith("## "):
            section = line[3:].strip()
            rep.sections.append(section)
            current = None
            continue
        if not section:
            m = re.match(r"^-\s*(PRD|PRD 지문|검토일|재검토|판정|대상 영역):\s*(.+)$", line)
            if m:
                rep.header[m.group(1)] = m.group(2).strip()
            continue
        m = QUESTION_HEAD.match(line)
        if m:
            title, seq = (m.group(3) or "").strip(), None
            sm = QUESTION_SEQ.search(title)
            if sm:
                seq = (int(sm.group(1)), int(sm.group(2)))
                title = title[: sm.start()].strip()
            current = Question(m.group(1), m.group(2), title, section, line=i, seq=seq)
            rep.questions.append(current)
            continue
        if line.startswith("### "):
            if section in [a[2] for a in AREAS] or re.match(r"^###\s+\[P", line):
                rep.malformed_questions.append(i)
            current = None
            continue
        if current is not None:
            fm = re.match(r"^-\s*([^:]+):\s*(.*)$", line)
            if fm:
                current.fields[fm.group(1).strip()] = fm.group(2).strip()
            continue
        cells = split_row(line)
        if section == "요약":
            if cells:
                label = cells[0]
                if label in [a[1] for a in AREAS]:
                    if label in rep.summary_raw:
                        rep.duplicate_summary.append(label)
                    rep.summary_raw[label] = cells[1:]
                    vals: dict[str, int | None] = {}
                    for col, v in zip(SUMMARY_COLS, cells[1:]):
                        vals[col] = int(v) if v.isdigit() else None
                    rep.summary[label] = vals
            elif line.startswith("- "):
                rep.notes.append(line)
        elif section == DESIGN_SECTION and cells and re.fullmatch(ID_RE, cells[0]):
            rep.design_items[cells[0]] = cells[1:]
        elif section == "판정 상세" and cells and re.fullmatch(ID_RE, cells[0]):
            if cells[0] in rep.verdicts:
                rep.duplicate_verdicts.append(cells[0])
            rep.verdicts[cells[0]] = (cells[1] if len(cells) > 1 else "", cells[2] if len(cells) > 2 else "")
        elif section == CLOSED_SECTION and cells and re.fullmatch(ID_RE, cells[0]):
            rep.closed_items.append((i, cells))
        elif section in (DESIGN_SECTION, CLOSED_SECTION, "판정 상세") and cells and cells[0] != "ID" and not re.fullmatch(r"[:\- ]+", cells[0]):
            rep.malformed_rows.append(i)
    return rep


def redirect_target(reason: str) -> str | None:
    m = re.search(rf"질문은\s+({ID_RE})(?![\w-])", reason)
    return m.group(1) if m else None
