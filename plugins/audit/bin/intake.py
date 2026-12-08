"""회계사가 준 폴더의 자료를 감사 건 `00 받은자료` 로 복사한다(0.4.23).

2026-12-09 대표: 자료 폴더 링크를 주면 에이전트가 넣고 정리까지 해야 한다. 0.4.21 까지는 「옮기기는 회계사」 였다.
받은자료가 원본이라는 원칙은 그대로다. 그래서 이 스크립트만 넣고, 에이전트의 Edit · Write 막기(guard_edit)는 그대로 둔다.

- 원본 폴더는 읽기만 한다. 옮기지 않고 복사한다. 복사한 뒤 SHA-256 으로 원본과 대조한다.
- 넣을 폴더: 원본이 이미 받은자료 하위 폴더(회사제시 · 분개장 …)로 나뉘어 있으면 같은 이름 폴더로, 아니면 파일 이름으로, 그래도 모르면 기타.
- 조서 폴더(`2000 위험평가` 처럼 네 자리 번호로 시작) · 작업 폴더 안의 파일은 받은자료가 아니라서 넣지 않고 따로 알린다.
- 같은 이름에 내용이 다른 파일이 이미 있으면 덮지 않는다. 어느 판을 쓸지는 회계사가 정한다.
- 기록: `_기록/받은자료복사_<날짜>.md` 표, 진행메모 「날짜별 기록」 몇 줄.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import re
import shutil
from pathlib import Path

RECEIVED = "00 받은자료"
SUBS = ("전기", "회사제시", "분개장", "명세서", "계약서", "의사록", "잔액증명", "조회회신", "세무신고", "증빙", "회사답변", "기타")
JUNK = {"desktop.ini", "thumbs.db", ".ds_store"}
# 조서 폴더는 1000 감사계약 · 2000 위험평가 … 8000 감사완결. 연도 폴더(2025 기말감사)는 조서가 아니다(12-09 시험)
WORK_DIR = re.compile(r"^([1-8]\d00\s|_작업$|_색인$|_기록$|_보관$|\.claude$)")
# 파일 이름으로 넣을 곳을 고른다. 위에서부터 처음 맞는 것
KEYWORDS = (
    ("전기", ("감사보고서", "전기조서", "전기정산표", "전기 정산표")),
    ("회사제시", ("시산표", "재무제표", "재무상태표", "손익계산서", "자본변동표", "현금흐름표")),
    ("분개장", ("분개장", "분개", "전표")),
    ("잔액증명", ("잔액증명", "잔고증명", "잔액확인")),
    ("조회회신", ("조회서", "회신")),
    ("의사록", ("의사록",)),
    ("계약서", ("계약",)),
    ("세무신고", ("신고서", "세무조정", "부가세", "법인세", "원천세")),
    ("명세서", ("명세", "원장", "대장", "내역")),
    ("증빙", ("영수증", "세금계산서", "증빙", "청구서")),
    ("회사답변", ("답변", "회신메일")),
)


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _junk(p: Path) -> bool:
    n = p.name.lower()
    return n in JUNK or n.startswith("~$") or n.endswith(".tmp")


def guess_sub(name: str) -> str:
    if name.lower().endswith((".dsd",)):
        return "회사제시"
    for sub, keys in KEYWORDS:
        if any(k in name for k in keys):
            return sub
    return "기타"


def place(rel: Path, to: str | None = None) -> tuple[str | None, Path | None]:
    """원본 안 상대 경로 → (넣을 하위 폴더, 그 안의 상대 경로). 조서 · 작업 폴더면 (None, None)."""
    parts = rel.parts
    if to:
        return to, rel
    if any(WORK_DIR.match(p) for p in parts[:-1]):
        return None, None
    for i, p in enumerate(parts[:-1]):        # 원본이 이미 받은자료 하위 폴더로 나뉘어 있으면 그대로
        if p in SUBS:
            return p, Path(*parts[i + 1:])
    return guess_sub(rel.name), Path(rel.name)


def _next_name(d: Path, stem: str) -> Path:
    p = d / f"{stem}.md"
    k = 2
    while p.exists():
        p = d / f"{stem}_{k}.md"
        k += 1
    return p


def intake(case, src, to: str | None = None, today: str | None = None) -> dict:
    case, src = Path(case).resolve(), Path(src).resolve()
    if to and to not in SUBS:
        raise ValueError(f"넣을 폴더는 {' · '.join(SUBS)} 가운데 하나입니다: {to}")
    if not src.is_dir():
        raise FileNotFoundError(f"자료 폴더가 없습니다: {src}")
    dest_root = case / RECEIVED
    if src == case or case in src.parents or src in case.parents:
        raise ValueError(f"자료 폴더가 감사 건 폴더와 겹칩니다: {src}")
    today = today or _dt.date.today().isoformat()
    rows, skipped, conflicts = [], [], []
    for f in sorted(p for p in src.rglob("*") if p.is_file()):
        rel = f.relative_to(src)
        if _junk(f):
            continue
        sub, inner = place(rel, to)
        if sub is None:
            skipped.append(str(rel))
            continue
        dst = dest_root / sub / inner
        h = _sha(f)
        if dst.exists():
            if _sha(dst) == h:
                rows.append((str(rel), f"{sub}/{inner.as_posix()}", "이미 있음", h[:16]))
            else:
                conflicts.append(str(rel))
                rows.append((str(rel), f"{sub}/{inner.as_posix()}", "같은 이름 다른 내용(넣지 않음)", h[:16]))
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, dst)
        ok = _sha(dst) == h
        rows.append((str(rel), f"{sub}/{inner.as_posix()}", "복사 · 일치" if ok else "복사 · 불일치", h[:16]))
    copied = [r for r in rows if r[2].startswith("복사")]
    bad = [r for r in rows if r[2] == "복사 · 불일치"]
    log_dir = case / "_기록"
    log_dir.mkdir(parents=True, exist_ok=True)
    log = _next_name(log_dir, f"받은자료복사_{today}")
    lines = [f"# 받은자료 복사 {today}", "",
             f"- 원본(읽기만 함): {src}",
             f"- 복사 {len(copied)}개(원본과 다른 것 {len(bad)}개) · 이미 있음 {sum(r[2] == '이미 있음' for r in rows)}개 · "
             f"같은 이름 다른 내용 {len(conflicts)}개 · 조서라서 넣지 않음 {len(skipped)}개", "",
             "| 원본 | 넣은 곳(00 받은자료 아래) | 결과 | SHA-256 앞 16자리 |", "|---|---|---|---|"]
    lines += [f"| {a} | {b} | {c} | {d} |" for a, b, c, d in rows]
    if skipped:
        lines += ["", "## 조서 · 작업 폴더라서 넣지 않은 파일", ""] + [f"- {s}" for s in skipped]
    log.write_text("\n".join(lines) + "\n", encoding="utf-8")
    empty = [s for s in SUBS if not any(p.is_file() and not _junk(p) for p in (dest_root / s).rglob("*"))]
    out = {"원본": str(src), "복사": len(copied), "불일치": [r[0] for r in bad], "이미 있음": sum(r[2] == "이미 있음" for r in rows),
           "같은 이름 다른 내용": conflicts, "조서라서 넣지 않음": skipped, "빈 폴더": empty,
           "넣은 곳": {r[0]: r[1] for r in rows if r[2].startswith("복사")}, "기록": str(log)}
    _memo(case, today, out, log)
    return out


def _few(xs, n=5) -> str:
    return ", ".join(xs[:n]) + (f" 외 {len(xs) - n}개" if len(xs) > n else "")


def _memo(case: Path, today: str, r: dict, log: Path) -> None:
    memo = case / "진행메모.md"
    if not memo.is_file():
        return
    t = memo.read_text(encoding="utf-8")
    by_sub: dict[str, int] = {}
    for v in r["넣은 곳"].values():
        by_sub[v.split("/")[0]] = by_sub.get(v.split("/")[0], 0) + 1
    block = [f"- 받은자료 복사(hub.py intake): 원본 `{r['원본']}` 에서 {r['복사']}개. "
             + (" · ".join(f"{k} {n}" for k, n in by_sub.items()) or "새로 넣은 파일 없음")
             + f". 원본과 다른 것 {len(r['불일치'])}개. 표는 `_기록/{log.name}`."]
    if r["같은 이름 다른 내용"]:
        block.append(f"  - 같은 이름 다른 내용이라 넣지 않음: {_few(r['같은 이름 다른 내용'])}. 어느 판을 쓸지 회계사가 정한다")
    if r["조서라서 넣지 않음"]:
        block.append(f"  - 조서라서 넣지 않음: {_few(r['조서라서 넣지 않음'])}")
    if r["빈 폴더"]:
        block.append(f"  - 아직 빈 폴더: {' · '.join(r['빈 폴더'])}")
    head = "## 날짜별 기록"
    day = f"### {today}"
    if head not in t:
        t = t.rstrip() + f"\n\n{head}\n"
    i = t.index(head) + len(head)
    rest = t[i:]
    if rest.lstrip("\n").startswith(day):          # 오늘 칸이 맨 위에 있으면 그 아래에 붙인다
        j = i + rest.index(day) + len(day)
        t = t[:j] + "\n\n" + "\n".join(block) + t[j:]
    else:
        t = t[:i] + f"\n\n{day}\n\n" + "\n".join(block) + "\n" + rest
    memo.write_text(t, encoding="utf-8")
