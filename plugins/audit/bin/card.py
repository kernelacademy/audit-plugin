"""감사 루트 · 회사 CLAUDE.md 머리 칸(사무소 정보 · 회사 카드)을 읽고 채운다(0.4.23).

2026-12-09 대표: 처음에 최대한 빨리 채워지게, 설치는 감사 루트를 만들 때 사무소 정보를, 새회사는 회사 폴더를 만들 때
회사 칸을 묻는다. 묻지 못했거나 모른다고 한 칸은 자료를 읽은 뒤 AI 가 초안을 넣고 「AI 초안, 회계사 확인 전」 을 붙인다.

- 칸은 `- 이름: 값` 한 줄이다. 값이 괄호로 시작하는 안내문이거나 비었으면 빈칸이다.
- AI 초안(--ai)은 빈칸과 AI 초안 칸만 고친다. 회계사가 적은 값은 덮지 않는다.
- 회사 「보고서 목표일」 은 `_색인/감사건.json` 의 report_due 에도 적는다(현황 화면이 그 값을 쓴다).
"""
from __future__ import annotations

import datetime as _dt
import json
import re
from pathlib import Path

AI_MARK = "AI 초안, 회계사 확인 전"
ROOT_SECTION = "## 사무소 정보"
ROOT_FIELDS = {
    "감사인(사무소)": "(설치 때 묻는다. 감사보고서 · 요청 메일에 쓰는 이름)",
    "업무수행이사(검토자)": "(설치 때 묻는다)",
    "담당 회계사(작성자)": "(설치 때 묻는다. 조서 작성자 칸에 쓴다)",
    "주로 쓰는 회계기준": "(설치 때 묻는다. 일반기업회계기준 · K-IFRS · 중소기업회계기준)",
    "보고서 목표일 기본": "결산일 + 80일",
    "요청 메일 서명": "(설치 때 묻는다. 이름 · 연락처 · 메일)",
}
CASE_FIELDS = {
    "업종": "(새회사 때 묻는다. 모르면 받은자료에서 AI 가 초안)",
    "감사 구분": "(새회사 때 묻는다. 초도감사 · 계속감사)",
    "보고서 목표일": "(새회사 때 묻는다. 비우면 사무소 기본)",
    "회사 담당자와 연락 방식": "(새회사 때 묻는다)",
    "작년 감사 이슈": "(새회사 때 묻는다. 모르면 `00 받은자료/전기/` 의 전기조서 · 감사보고서를 읽고 AI 가 초안)",
}
# 0.4.22 까지의 안내문도 빈칸으로 본다
PLACEHOLDER = re.compile(r"^\(.*(묻는다|적는다|초안을 쓰고|회계사가 정한다).*\)$")
LINE = re.compile(r"(?m)^- (?P<k>[^:\n]+): ?(?P<v>.*)$")


def _blank(v: str) -> bool:
    v = v.strip()
    return not v or bool(PLACEHOLDER.match(v))


def _is_ai(v: str) -> bool:
    return AI_MARK in v


def read(md: Path, fields: dict) -> dict:
    t = md.read_text(encoding="utf-8") if md.is_file() else ""
    got = {m["k"].strip(): m["v"].strip() for m in LINE.finditer(t) if m["k"].strip() in fields}
    return {k: got.get(k, "") for k in fields}


def empty(md: Path, fields: dict) -> list[str]:
    return [k for k, v in read(md, fields).items() if _blank(v)]


def ensure_root_section(md: Path) -> bool:
    """옛 감사 루트 CLAUDE.md 에 사무소 정보 절을 넣는다(첫 문단 뒤). 넣었으면 True."""
    t = md.read_text(encoding="utf-8")
    if ROOT_SECTION in t:
        return False
    block = (ROOT_SECTION + "\n\n" + "\n".join(f"- {k}: {v}" for k, v in ROOT_FIELDS.items()) + "\n\n"
             "위 칸은 설치 때 묻고 hub.py card --root 로 적는다. 「사무소 정보 고쳐줘」 라고 하면 칸을 보이고 다시 묻는다. "
             "조서의 작성자 · 검토자 칸과 요청 메일 서명을 쓸 때 이 값을 쓴다. 회사 카드에 보고서 목표일이 없으면 현황 화면이 「보고서 목표일 기본」 으로 계산한다.\n\n")
    i = t.find("\n## ")
    t = t[:i + 1] + block + t[i + 1:] if i >= 0 else t.rstrip() + "\n\n" + block
    md.write_text(t, encoding="utf-8")
    return True


def ensure_case_lines(md: Path) -> list[str]:
    """옛 회사 CLAUDE.md 에 없는 칸 줄을 결산일 줄 아래에 더한다."""
    t = md.read_text(encoding="utf-8")
    have = {m["k"].strip() for m in LINE.finditer(t)}
    add = [k for k in CASE_FIELDS if k not in have]
    if not add:
        return []
    m = re.search(r"(?m)^- 결산일: .*$", t)
    ins = "".join(f"\n- {k}: {CASE_FIELDS[k]}" for k in add)
    t = t[:m.end()] + ins + t[m.end():] if m else t.rstrip() + "\n" + ins + "\n"
    md.write_text(t, encoding="utf-8")
    return add


def set_fields(md: Path, values: dict, ai: bool = False, basis: str = "", fields: dict | None = None) -> dict:
    """칸을 채운다. 돌려주는 값: {"고침": [...], "건너뜀": {칸: 까닭}}."""
    t = md.read_text(encoding="utf-8")
    done, skip = [], {}
    for k, v in values.items():
        k, v = k.strip(), str(v).strip()
        if fields is not None and k not in fields:
            skip[k] = f"없는 칸입니다({' · '.join(fields)})"
            continue
        if not v:
            skip[k] = "값이 비었습니다"
            continue
        pat = re.compile(rf"(?m)^- {re.escape(k)}: ?(.*)$")
        m = pat.search(t)
        if ai and m and not (_blank(m.group(1)) or _is_ai(m.group(1))):
            skip[k] = "회계사가 적은 값이 있어 덮지 않았습니다"
            continue
        if ai:
            v = f"{v} ({AI_MARK}" + (f" · 근거: {basis}" if basis else "") + ")"
        line = f"- {k}: {v}"
        if m:
            t = t[:m.start()] + line + t[m.end():]
        else:                                        # 칸 줄은 ensure_* 가 먼저 만든다. 그래도 없으면 끝에 붙인다
            t = t.rstrip() + "\n" + line + "\n"
        done.append(k)
    md.write_text(t, encoding="utf-8")
    return {"고침": done, "건너뜀": skip}


def _bad_date(v: str) -> bool:
    try:
        _dt.date.fromisoformat(v)
        return not re.fullmatch(r"\d{4}-\d{2}-\d{2}", v)
    except ValueError:
        return True


def set_case(case: Path, values: dict, ai: bool = False, basis: str = "") -> dict:
    case = Path(case)
    md = case / "CLAUDE.md"
    ensure_case_lines(md)
    due = values.get("보고서 목표일", "").strip()
    if due and _bad_date(due):
        values = {k: v for k, v in values.items() if k != "보고서 목표일"}
        r = set_fields(md, values, ai, basis, CASE_FIELDS)
        r["건너뜀"]["보고서 목표일"] = "날짜는 YYYY-MM-DD 로 적어 주십시오"
        return r
    r = set_fields(md, values, ai, basis, CASE_FIELDS)
    if due and "보고서 목표일" in r["고침"] and not ai:
        f = case / "_색인" / "감사건.json"
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            d["report_due"] = due
            f.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        except (OSError, ValueError):
            r["건너뜀"]["감사건.json"] = "색인이 없어 현황 목표일에는 넣지 못했습니다"
    return r


def fill_case_from_index(case: Path) -> list[str]:
    """요청자료 엔진이 읽어 둔 값으로 회사 빈칸을 AI 초안으로 채운다(업종 · 감사 구분). 채운 칸 이름."""
    case = Path(case)
    md = case / "CLAUDE.md"
    try:
        d = json.loads((case / "_색인" / "감사건.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not md.is_file() or not isinstance(d, dict):
        return []
    ensure_case_lines(md)
    cur = read(md, CASE_FIELDS)
    vals = {}
    ind = ((d.get("company") or {}).get("industry") or "").strip()
    if ind and _blank(cur["업종"]):
        vals["업종"] = ind
    kind = (d.get("engagement_kind") or "").strip()
    if kind and _blank(cur["감사 구분"]):
        vals["감사 구분"] = kind
    if not vals:
        return []
    return set_fields(md, vals, ai=True, basis="_색인/감사건.json(요청자료 엔진 판독)", fields=CASE_FIELDS)["고침"]


def root_report_days(root) -> int | None:
    """사무소 정보의 「보고서 목표일 기본: 결산일 + N일」."""
    md = Path(root) / "CLAUDE.md"
    v = read(md, ROOT_FIELDS).get("보고서 목표일 기본", "")
    m = re.search(r"(\d+)\s*일", v)
    return int(m.group(1)) if m else None
