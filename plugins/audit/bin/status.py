"""감사 루트의 회사 전부를 HTML 한 파일(_현황.html)로 모은다.

게시용(_현황_게시.html)은 claude.ai 아티팩트로 그대로 올리는 판이다. 문서 머리 없이 본문만 쓰고,
밝은 · 어두운 테마를 모두 정하고, 작업 로그의 PC 절대 경로를 지운다."""
from __future__ import annotations

import datetime
import html
import json
import re
from pathlib import Path

from facts import last_mark, new_received, open_items, pbc_counts, read_records, received_files
from paths import MEMO, ROOT_MARK, case_info, find_case, list_cases, say

MANAGER_DIR = "_감사매니저"
from tokens import BASIS_USD, usd_of_totals

# 색은 Kernel Academy 「오늘의 AI 비타민」 토큰(남색 글자 · 옅은 초록 블록 · 잎색 강조)을 따른다. AI감사팀 화면과 같다.
_LIGHT = ("--bg:#f5f7f4;--card:#ffffff;--ink:#16264a;--body:#1f2937;--mute:#6b7280;--line:#dfe5db;"
          "--block:#f1f6ef;--leaf:#4b6b3f;--warn:#8a5a00;--warn-soft:#fbf0d9")
_DARK = ("--bg:#0e1310;--card:#151b17;--ink:#dfe7f5;--body:#d5dbd6;--mute:#98a29b;--line:#27302a;"
         "--block:#1b241e;--leaf:#a9c79b;--warn:#e5b65f;--warn-soft:#33270f;color-scheme:dark")
_FONT = '-apple-system,BlinkMacSystemFont,"Apple SD Gothic Neo","Pretendard","Malgun Gothic",sans-serif'
_BODY = f"""*{{box-sizing:border-box}}
body{{margin:0;font-family:{_FONT};font-size:14px;line-height:1.6;background:var(--bg);color:var(--body);word-break:keep-all}}
h1{{font-size:21px;margin:8px 0;color:var(--ink);font-weight:800}}h2{{font-size:16px;margin:26px 0 8px;color:var(--ink);font-weight:800;padding-bottom:6px;border-bottom:1px solid var(--line)}}h3{{font-size:14px;margin:12px 0 4px;color:var(--ink)}}
.meta{{color:var(--mute);font-size:12px}}
.tok{{display:flex;gap:8px 20px;flex-wrap:wrap;background:var(--block);border-radius:12px;padding:10px 16px;font-size:13px;font-variant-numeric:tabular-nums}}
.tok b{{color:var(--ink)}}
.wrap{{overflow-x:auto;border:1px solid var(--line);border-radius:12px}}
table{{width:100%;border-collapse:collapse;background:var(--card);font-size:13px}}
td,th{{border-bottom:1px solid var(--line);padding:7px 10px;text-align:left;vertical-align:top;white-space:nowrap}}
th{{color:var(--leaf);font-weight:700;background:var(--block)}}
tr:last-child td{{border-bottom:0}}
td.text{{white-space:normal;min-width:240px;overflow-wrap:anywhere}}
.miss{{color:var(--warn);font-weight:700}}
ul{{margin:0;padding-left:18px;font-size:13px}}
li::marker{{color:var(--leaf)}}"""
CSS = f""":root{{{_LIGHT}}}
@media (prefers-color-scheme:dark){{:root{{{_DARK}}}}}
{_BODY}
main{{max-width:1100px;margin:0 auto;padding:16px}}"""

CSS_PUBLISH = f"""/* 한 장짜리 현황: 토큰 요약, 회사 표, 남은 일, 작업 로그 */
:root{{{_LIGHT}}}
@media (prefers-color-scheme:dark){{:root:not([data-theme="light"]){{{_DARK}}}}}
:root[data-theme="dark"]{{{_DARK}}}
{_BODY}
main{{max-width:1100px;margin:0 auto;padding-block:16px;padding-left:max(16px,env(safe-area-inset-left,0px));padding-right:max(16px,env(safe-area-inset-right,0px))}}"""

PUBLISH_NAME = "_현황_게시.html"
URL_KEY = "status_artifact_url"
URL_OK = re.compile(r"https://claude\.ai/(code/)?artifact/[A-Za-z0-9_-]+")
_ABS = re.compile(r"(?:[A-Za-z]:[\\/]|\\\\|/(?:Users|home)/)[^\s<>\"'|]*")


# ---------------------------------------------------------------- 회사 한 건의 상태(2026-11-27, 법인세 _법인세실장 현황과 같은 꼴)
# 진도 다섯 단계. 받은자료 폴더(00 받은자료)는 보지 않는다. 앞에서부터 처음으로 끝나지 않은 단계가 지금 단계다
STAGES = [
    ("시작", "요청자료 목록", ["_색인/시작자료.json"]),
    ("위험평가", "정산표(8100B)", ["8000 감사완결/**/*정산표*/**/*.xlsx", "8000 감사완결/**/WTB_*.xlsx", "**/8100B_정산표*.xlsx"]),
    ("실행", "분개테스트 · 계정별 조서", ["3000 위험대응/**/*.xlsx", "4000 계정별/**/*.xlsx"]),
    ("보고", "DSD 초안 · 푸팅", ["8000 감사완결/**/*.dsd", "8000 감사완결/**/*푸팅*.xlsx", "**/*푸팅*.xlsx"]),
    ("종결", "보관", ["_보관/**/*.*"]),
]
REPORT_DAYS = 80                     # 감사보고서 목표일 기본값: 결산일 + 80일(12월 결산이면 3월 셋째 주, 정기주총 일주일 전)
SOON_DAYS = 30                       # 목표일까지 이 날수 안인데 정산표가 없으면 위험
_CIRCLED = re.compile(r"[①②③④⑤⑥⑦⑧⑨⑩]")
_DATE_HEAD = re.compile(r"^## (\d{4}-\d{2}-\d{2})")


def _files(case: Path, pats: list[str]) -> list[Path]:
    out = []
    for pat in pats:
        for p in case.glob(pat):
            if p.is_file() and "00 받은자료" not in p.parts and not p.name.startswith("~$"):
                out.append(p)
    return out


def _stage(case: Path) -> tuple[int, list[dict]]:
    """(지금 단계 번호, 단계마다 {name, what, done})."""
    rows = [{"name": n, "what": w, "done": bool(_files(case, pats))} for n, w, pats in STAGES]
    now = next((i for i, r in enumerate(rows) if not r["done"]), len(rows))
    return now, rows


def _due(case: Path, fy_end: str) -> tuple[str, bool]:
    """(감사보고서 목표일, 기본값인가). 감사건.json 의 report_due 가 있으면 그것."""
    try:
        d = json.loads((case / "_색인" / "감사건.json").read_text(encoding="utf-8"))
        if isinstance(d, dict) and d.get("report_due"):
            return str(d["report_due"])[:10], False
    except (OSError, ValueError):
        pass
    days = REPORT_DAYS
    try:                                             # 0.4.23 사무소 정보의 「보고서 목표일 기본: 결산일 + N일」
        from card import root_report_days
        from paths import find_root
        r = find_root(case)
        days = (root_report_days(r) if r else None) or REPORT_DAYS
    except Exception:  # noqa: BLE001  목표일 기본값은 못 읽어도 화면은 낸다
        pass
    try:
        return (datetime.date.fromisoformat(fy_end) + datetime.timedelta(days=days)).isoformat(), True
    except ValueError:
        return "", True


def _next_actions(case: Path) -> list[dict]:
    try:
        d = json.loads((case / "_색인" / "감사건.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    acts = d.get("next_actions") if isinstance(d, dict) else None
    return [a for a in acts or [] if isinstance(a, dict) and a.get("title")]


def _missing(case: Path) -> list[str]:
    try:
        d = json.loads((case / "_색인" / "문서목록.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    miss = d.get("missing") if isinstance(d, dict) else None
    return [str(m.get("item") or m) if isinstance(m, dict) else str(m) for m in miss or []]


def _memo(case: Path) -> str:
    p = Path(case) / MEMO
    return p.read_text(encoding="utf-8") if p.is_file() else ""


LABELS = ("확인 필요", "찾은 이상", "회계사가 정할 것")      # 진행메모 날짜별 기록의 이 꼬리표 줄을 검토결과로 올린다(0.4.22)
DECIDE_HEAD = "회계사가 정할 것"


def _memo_items(memo: str, limit_days: int) -> list[dict]:
    """진행메모에서 검토결과 줄을 모은다. {text, src, kind}.
    - 날짜별 기록(## YYYY-MM-DD)의 최근 limit_days 일: 「- 확인 필요 · 찾은 이상 · 회계사가 정할 것: …」 줄(①② 로 나뉘면 나눠서),
      그 날 안의 「### 찾은 이상」 · 「### 회계사가 정할 것」 절의 「- 」 줄
    - 맨 위 「## 회계사가 정할 것」 절의 「- 」 줄(날짜와 상관없이 지금 남은 것)"""
    out, seen_days, day, sub, top = [], [], "", "", ""
    for line in memo.splitlines():
        m = _DATE_HEAD.match(line)
        if m:
            day, sub, top = m.group(1), "", ""
            if day not in seen_days:
                seen_days.append(day)
            continue
        if line.startswith("## "):
            day, sub, top = "", "", line[3:].strip()
            continue
        if line.startswith("### "):
            sub = next((x for x in LABELS if x in line), "")
            continue
        s = line.strip()
        if not s.startswith("- ") or s.startswith("- [x]"):
            continue
        if top == DECIDE_HEAD:
            t = s[2:].removeprefix("[ ]").strip()
            if t:
                out.append({"text": t, "src": "진행메모 회계사가 정할 것", "kind": DECIDE_HEAD})
            continue
        if not day or len(seen_days) > limit_days:
            continue
        if sub:
            out.append({"text": s[2:].strip(), "src": f"진행메모 {day}", "kind": sub})
            continue
        kind = next((x for x in LABELS if s.startswith(f"- {x}")), "")
        if not kind:
            continue
        body = _HEAD.sub("", s, count=1).strip()
        parts = [x.strip(" ,·") for x in _CIRCLED.split(body) if x.strip(" ,·")]
        if len(parts) <= 1 and len(body) > 60:
            parts = _split_top(body)
        out += [{"text": x, "src": f"진행메모 {day}", "kind": kind} for x in parts]
    return out


def _findings(case: Path, memo: str, limit_days: int = 3) -> list[dict]:
    """주요 검토결과: 진행메모의 확인 필요 · 찾은 이상 · 회계사가 정할 것, _색인/이슈.json, 수행중요성 임시값.
    숫자는 스킬 · 진행메모에 적힌 글 그대로 옮긴다(현황이 새로 계산하지 않는다)."""
    out, keys = [], set()
    for x in _memo_items(memo, limit_days):
        if x["text"] not in keys:
            keys.add(x["text"])
            out.append({"text": (f"[{x['kind']}] " if x["kind"] != "확인 필요" else "") + x["text"], "src": x["src"]})
    try:
        iss = json.loads((case / "_색인" / "이슈.json").read_text(encoding="utf-8"))
        for x in (iss.get("issues") if isinstance(iss, dict) else iss) or []:
            t = x.get("title") or x.get("text") if isinstance(x, dict) else str(x)
            if t:
                out.append({"text": str(t), "src": "_색인/이슈.json"})
    except (OSError, ValueError):
        pass
    try:
        pm = json.loads((case / "_색인" / "수행중요성.json").read_text(encoding="utf-8"))
        if isinstance(pm, dict) and pm.get("pm") and not pm.get("confirmed"):
            out.append({"text": f"[회계사가 정할 것] 수행중요성 임시값 {int(pm['pm']):,}원으로 진행 중(임시 · 회계사 확인 전)",
                        "src": "_색인/수행중요성.json"})
    except (OSError, ValueError):
        pass
    return out


_HEAD = re.compile(r"^- (확인 필요|찾은 이상|회계사가 정할 것)[^:：]{0,40}[:：]?")


def _split_top(text: str) -> list[str]:
    """괄호 밖의 「, 」 에서만 나눈다(괄호 안 목록은 한 항목으로 둔다)."""
    out, depth, cur = [], 0, ""
    for i, ch in enumerate(text):
        depth += ch in "(（[「" 
        depth -= ch in ")）]」" and depth > 0
        if ch == "," and depth == 0 and text[i + 1:i + 2] == " ":
            out.append(cur.strip())
            cur = ""
            continue
        cur += ch
    out.append(cur.strip())
    return [x for x in out if x]


def _decide(memo_open: list[str], acts: list[dict], memo: str = "") -> list[str]:
    """정해 주실 것: 진행메모 「회계사가 정할 것」 절, 남은 일 가운데 회계사 몫, 엔진 다음 할 일의 회계사 줄."""
    out = [x["text"] for x in _memo_items(memo, 0) if x["kind"] == DECIDE_HEAD]
    out += [x for x in memo_open if "회계사" in x and x not in out]
    out += [a["title"] for a in acts if a.get("who") == "회계사" and a["title"] not in out]
    return out


def _status(stage_now: int, days_left: int | None, missing: int, decide: int,
            due_default: bool = False) -> tuple[str, str]:
    """(상태, 까닭). 위험 · 주의 · 계획대로 · 끝. 상수는 이 파일 위쪽(확인 전 기본값).
    목표일을 정하지 않아 기본값(결산일 + 80일)이 이미 지났으면 위험으로 보지 않고 목표일을 정해 달라고 한다
    (지난 연도 실습 자료나 늦게 맡은 건이 모두 위험으로 뜨던 것, 2026-12-05 시나리오 11단계)."""
    if stage_now >= len(STAGES):
        return "끝", "보관까지 마침"
    if due_default and days_left is not None and days_left < 0:
        why = ["보고서 목표일을 정해 주세요(기본값 결산일 + 80일이 지났음)"]
        if missing:
            why.append(f"빠진 자료 {missing}건")
        if decide:
            why.append(f"정해 주실 것 {decide}건")
        return "주의", " · ".join(why)
    if days_left is not None and days_left < 0:
        return "위험", f"보고서 목표일 지남 {-days_left}일({STAGES[stage_now][0]} 단계)"
    if days_left is not None and days_left <= SOON_DAYS and stage_now <= 1:
        return "위험", f"목표일 {days_left}일 남았는데 정산표 전"
    why = []
    if missing:
        why.append(f"빠진 자료 {missing}건")
    if decide:
        why.append(f"정해 주실 것 {decide}건")
    if why:
        return "주의", " · ".join(why)
    return "계획대로", "막힌 것 없음"


def collect(root, today: str | None = None) -> dict:
    today = today or datetime.date.today().isoformat()
    out = {"cases": [], "log": [], "tokens": {"today": 0, "by_case": {}, "usd_today": 0.0, "usd_by_case": {}},
           "made_at": datetime.datetime.now().isoformat(timespec="seconds"), "today": today, "root": str(root),
           "brief": _brief(root)}
    for case in list_cases(root):
        info = case_info(case)
        name = f"{info['company']} {info['fy_end'][:4]}".strip()
        recs = read_records(case)
        memo = _memo(case)
        opened = open_items(case)
        acts = _next_actions(case)
        missing = _missing(case)
        now, stages = _stage(Path(case))
        due, due_default = _due(Path(case), info["fy_end"])
        try:
            days_left = (datetime.date.fromisoformat(due) - datetime.date.fromisoformat(today)).days if due else None
        except ValueError:
            days_left = None
        decide = _decide(opened, acts, memo)
        status, reason = _status(now, days_left, len(missing), len(decide), due_default)
        nxt = next((x for x in opened if "회계사" not in x), "") or next(
            (a["title"] for a in acts if a.get("who") != "회계사"), "") or (
            f"{STAGES[now][1]} 만들기" if now < len(STAGES) else "")
        out["cases"].append({"name": name, "path": str(case), "fy_end": info["fy_end"], "pbc": pbc_counts(case),
                             "files": received_files(case), "new_files": new_received(case),
                             "marked_at": last_mark(case).get("at", ""), "open": opened,
                             "last_t": max((r["t"] for r in recs), default=""),
                             "stage_now": now, "stages": stages, "due": due, "due_default": due_default,
                             "days_left": days_left, "status": status, "reason": reason, "next": nxt,
                             "decide": decide, "missing": missing, "findings": _findings(Path(case), memo)})
        out["log"] += [{**r, "case": name, "case_path": str(case)} for r in recs]
        last: dict[str, dict] = {}
        for r in sorted(recs, key=lambda r: r["t"]):
            if r.get("kind") == "끝" and r.get("tokens"):
                last[r.get("session") or "?"] = r
        for session, r in last.items():
            if r["t"][:10] != today:
                continue
            t = int(r["tokens"].get("total", 0))
            out["tokens"]["today"] += t
            out["tokens"]["by_case"][name] = out["tokens"]["by_case"].get(name, 0) + t
            u = usd_of_totals(r["tokens"])
            out["tokens"]["usd_today"] += u
            out["tokens"]["usd_by_case"][name] = out["tokens"]["usd_by_case"].get(name, 0.0) + u
    order = {"위험": 0, "주의": 1, "계획대로": 2, "끝": 3}
    out["cases"].sort(key=lambda c: (order.get(c["status"], 9), c["days_left"] if c["days_left"] is not None else 9999))
    out["log"].sort(key=lambda r: r["t"], reverse=True)
    out["log"] = out["log"][:100]
    return out


def _brief(root) -> dict:
    """감사매니저가 쓴 가장 최근 브리핑(_감사매니저/브리핑_<날짜>.md)."""
    d = Path(root) / MANAGER_DIR
    files = sorted(d.glob("브리핑_*.md")) if d.is_dir() else []
    if not files:
        return {}
    return {"name": files[-1].name, "text": files[-1].read_text(encoding="utf-8")}


def scrub(detail: str, case_path: str) -> str:
    """게시용: PC 절대 경로를 지운다. 회사 폴더 아래는 그 아래 경로만, 그 밖은 파일 이름만 남긴다."""
    s = str(detail or "")
    if case_path:
        for sep in ("\\", "/"):
            s = s.replace(case_path.rstrip("\\/") + sep, "")
        s = s.replace(case_path.rstrip("\\/"), "회사 폴더")
    s = _ABS.sub(lambda m: "(회사 폴더 바깥) " + re.split(r"[\\/]", m.group(0).rstrip("\\/"))[-1], s)
    return s.replace("\\", "/")


_VIEW = """
.top{display:flex;justify-content:space-between;align-items:center;padding:12px 4px;border-bottom:1px solid var(--line);margin-bottom:12px}
.top b{color:var(--ink);font-size:15px}
.lede{font-size:20px;font-weight:800;color:var(--ink);margin:6px 0 2px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px;margin:14px 0 18px}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:12px 14px}
.card .k{font-size:12px;color:var(--mute)}.card .v{font-size:22px;font-weight:800;color:var(--ink);font-variant-numeric:tabular-nums}
.card .s{font-size:12px;color:var(--mute)}
.card.bad{border-color:var(--bad)}.card.hot{border-color:var(--leaf)}
.dot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:6px;vertical-align:1px}
.d-위험{background:var(--bad)}.d-주의{background:var(--warn)}.d-계획대로{background:var(--leaf)}.d-끝{background:var(--mute)}
.pill{display:inline-block;border-radius:999px;padding:1px 9px;font-size:12px;font-weight:700}
.p-위험{background:var(--bad-soft);color:var(--bad)}.p-주의{background:var(--warn-soft);color:var(--warn)}
.p-계획대로{background:var(--block);color:var(--leaf)}.p-끝{background:var(--block);color:var(--mute)}
.case{background:var(--card);border:1px solid var(--line);border-radius:12px;margin:8px 0}
.case>summary{list-style:none;cursor:pointer;display:grid;grid-template-columns:96px 1.3fr 1.2fr 1.6fr 1.6fr 92px;gap:10px;padding:11px 14px;align-items:start}
.case>summary::-webkit-details-marker{display:none}
.case[open]>summary{border-bottom:1px solid var(--line)}
.hdr{display:grid;grid-template-columns:96px 1.3fr 1.2fr 1.6fr 1.6fr 92px;gap:10px;padding:0 14px;font-size:12px;color:var(--mute);font-weight:700}
.bar{display:flex;gap:3px;margin:4px 0 3px}.bar i{flex:1;height:5px;border-radius:3px;background:var(--line)}
.bar i.on{background:var(--leaf)}
.sub{font-size:12px;color:var(--mute)}
.body{padding:10px 16px 14px;display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:14px}
.body h4{margin:2px 0 6px;font-size:13px;color:var(--ink)}
.body li{margin:2px 0}.src{color:var(--mute);font-size:11px}
details.sec{background:var(--card);border:1px solid var(--line);border-radius:12px;margin:10px 0;padding:10px 14px}
details.sec>summary{cursor:pointer;font-weight:800;color:var(--ink)}
.brief{white-space:pre-wrap;font-size:13px}
@media (max-width:760px){.case>summary,.hdr{grid-template-columns:1fr 1fr}.hdr{display:none}}
"""
_EXTRA_LIGHT = "--bad:#b42318;--bad-soft:#fdecea"
_EXTRA_DARK = "--bad:#ff8a80;--bad-soft:#3a1715"


def _main(data: dict, publish: bool) -> str:
    e = html.escape
    num = lambda v: f"{int(v):,}"  # noqa: E731
    cases = data["cases"]
    cnt = {k: sum(1 for c in cases if c["status"] == k) for k in ("계획대로", "주의", "위험", "끝")}
    decide_n = sum(len(c["decide"]) for c in cases)
    near = min((c for c in cases if c["days_left"] is not None and c["status"] != "끝"),
               key=lambda c: c["days_left"], default=None)

    def path(c, s):
        return scrub(s, c["path"]) if publish else s

    def due_text(c):
        if c["days_left"] is None:
            return "목표일 없음"
        dd = c["days_left"]
        t = f"D-{dd}" if dd >= 0 else f"{-dd}일 지남"
        return f"보고서 {c['due']} · {t}" + (" (기본값)" if c["due_default"] else "")

    rows = []
    for c in cases:
        bar = "".join(f'<i class="{"on" if s["done"] else ""}" title="{e(s["name"])} · {e(s["what"])}"></i>'
                      for s in c["stages"])
        stage = STAGES[c["stage_now"]][0] if c["stage_now"] < len(STAGES) else "끝"
        req = (f"요청 받음 {c['pbc'].get('받음', 0)} · 빠짐 {len(c['missing']) or c['pbc'].get('빠짐', 0)}"
               if c["pbc"] else "요청 목록 없음")
        top = c["findings"][:2]
        find = ("".join(f"<div>· {e(f['text'][:70])}{'…' if len(f['text']) > 70 else ''}</div>" for f in top)
                + (f'<div class="sub">외 {len(c["findings"]) - 2}건</div>' if len(c["findings"]) > 2 else "")) or '<span class="sub">아직 없음</span>'
        li = lambda xs: "".join(f"<li>{e(x)}</li>" for x in xs) or '<li class="sub">없음</li>'  # noqa: E731
        fl = "".join(f'<li>{e(f["text"])} <span class="src">{e(f["src"])}</span></li>' for f in c["findings"]) or '<li class="sub">없음</li>'
        rows.append(f"""<details class="case"><summary>
<div><span class="pill p-{e(c['status'])}"><span class="dot d-{e(c['status'])}"></span>{e(c['status'])}</span></div>
<div><b>{e(c['name'])}</b><div class="sub">{e(due_text(c))}</div></div>
<div><div class="bar">{bar}</div>지금 {e(stage)}<div class="sub">{e(req)} · 받은자료 {c['files']}개{f" · 새 자료 {len(c['new_files'])}개" if c['new_files'] else ""}</div></div>
<div>{find}</div>
<div>{e(c['reason'])}<div class="sub">다음: {e(c['next'] or '-')}</div></div>
<div>{f'<span class="pill p-주의">{len(c["decide"])}건</span>' if c['decide'] else '<span class="sub">-</span>'}</div>
</summary><div class="body">
<div><h4>주요 검토결과 {len(c['findings'])}건</h4><ul>{fl}</ul></div>
<div><h4>정해 주실 것 {len(c['decide'])}건</h4><ul>{li(c['decide'])}</ul><h4 style="margin-top:12px">빠진 자료 {len(c['missing'])}건</h4><ul>{li(c['missing'])}</ul></div>
<div><h4>그 밖의 남은 일</h4><ul>{li([x for x in c['open'] if x not in c['decide']])}</ul><p class="sub">회사 폴더 {e(path(c, c['path']))} · 마지막 작업 {e(c['last_t'][5:16] or '-')}</p></div>
</div></details>""")

    def detail(r):
        d = str(r.get("detail") or "")
        return scrub(d, r.get("case_path", "")) if publish else d

    log = "".join(
        f"<tr><td>{e(r['t'][5:16])}</td><td>{e(r['case'])}</td><td>{e(r['kind'])}</td>"
        f"<td class=\"text\">{e(detail(r))}</td></tr>" for r in data["log"][:40])
    t = data["tokens"]
    usd, by_usd = t.get("usd_today", 0.0), t.get("usd_by_case", {})
    tok = (f"<span>오늘 토큰 <b>{num(t['today'])}</b></span>"
           f"<span>API 단가로 환산하면 약 <b>${usd:,.2f}</b> · Max 요금제 월 ${BASIS_USD} 의 {usd / BASIS_USD * 100:.1f}%</span>"
           + "".join(f"<span>{e(k)} {num(v)} (약 ${by_usd.get(k, 0.0):,.2f})</span>" for k, v in t["by_case"].items()))
    brief = data.get("brief") or {}
    again = "다시 올리려면 「현황 게시해 주십시오」 라고 요청합니다" if publish else f"다시 만들려면 {say('현황')}"
    lede = (f"{len(cases)}곳 가운데 {cnt['계획대로']}곳 계획대로, {cnt['주의']}곳 주의, {cnt['위험']}곳 위험"
            + (f", {cnt['끝']}곳 끝" if cnt["끝"] else "")) if cases else "회사가 없습니다"
    near_txt = (f"{e(near['name'])} · {e(near['due'])}" if near else "-")
    near_v = (f"D-{near['days_left']}" if near and near["days_left"] >= 0 else (f"{-near['days_left']}일 지남" if near else "-"))
    return f"""<main>
<div class="top"><b>감사 현황</b><span class="meta">기준일 {e(data['today'])} · 만든 시각 {e(data['made_at'][11:16])}</span></div>
<p class="meta">감사매니저 · {again}</p>
<div class="lede">{lede}</div>
<p class="meta">상태는 보고서 목표일 · 진도 · 빠진 자료 · 정해 주실 것으로 정합니다(확인 전 기본 규칙). 검토결과 숫자는 스킬 결과와 진행메모에 적힌 그대로입니다.</p>
<div class="cards">
<div class="card"><div class="k">계획대로</div><div class="v"><span class="dot d-계획대로"></span>{cnt['계획대로']}곳</div><div class="s">막힌 것 없음</div></div>
<div class="card"><div class="k">주의</div><div class="v"><span class="dot d-주의"></span>{cnt['주의']}곳</div><div class="s">빠진 자료 · 정해 주실 것</div></div>
<div class="card{' bad' if cnt['위험'] else ''}"><div class="k">위험</div><div class="v"><span class="dot d-위험"></span>{cnt['위험']}곳</div><div class="s">목표일 지남 · 임박인데 정산표 전</div></div>
<div class="card{' hot' if decide_n else ''}"><div class="k">정해 주실 것</div><div class="v">{decide_n}건</div><div class="s">해당 여부 · 중요성 · 재요청 · 발송</div></div>
<div class="card"><div class="k">가장 가까운 보고서 목표일</div><div class="v">{near_v}</div><div class="s">{near_txt}</div></div>
</div>
<h2 style="border:0;margin-bottom:4px">감사 건 <span class="meta">급한 곳부터 · 줄을 누르면 검토결과 · 정해 주실 것 · 빠진 자료가 펼쳐집니다</span></h2>
<div class="hdr"><div>상태</div><div>회사</div><div>진도</div><div>주요 검토결과</div><div>걸린 것 · 다음</div><div>정해 주실 것</div></div>
{''.join(rows) or '<p class="meta">회사가 없습니다</p>'}
<details class="sec"><summary>감사매니저 브리핑 <span class="meta">{e(brief.get('name', '아직 없음'))}</span></summary><div class="brief">{e(brief.get('text', ''))}</div></details>
<details class="sec"><summary>작업 일지 <span class="meta">최근 40줄</span></summary><div class="wrap"><table><tr><th>시각</th><th>회사</th><th>종류</th><th>내용</th></tr>{log}</table></div></details>
<details class="sec"><summary>오늘 토큰</summary><div class="tok">{tok}</div></details>
<p class="meta" style="margin-top:18px">값은 감사 루트의 회사 폴더(_색인 · 진행메모 · _기록)에서만 읽습니다. 해당 여부 · 중요성 · 결론 · 감사의견과 메일 발송은 회계사가 합니다.</p>
</main>"""


def render(data: dict) -> str:
    return f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>감사 현황</title><style>{CSS}
:root{{{_EXTRA_LIGHT}}}@media (prefers-color-scheme:dark){{:root{{{_EXTRA_DARK}}}}}{_VIEW}</style></head><body>{_main(data, False)}</body></html>
"""


def render_publish(data: dict) -> str:
    """아티팩트 게시 규칙에 맞는 판: doctype · html · head · body 없이 title · style · 본문."""
    return (f'<title>감사 현황</title>\n<meta name="claude:viewport-fit-sides" content="cover">\n'
            f"<style>\n{CSS_PUBLISH}\n:root{{{_EXTRA_LIGHT}}}\n"
            f"@media (prefers-color-scheme:dark){{:root:not([data-theme=\"light\"]){{{_EXTRA_DARK}}}}}\n"
            f":root[data-theme=\"dark\"]{{{_EXTRA_DARK}}}\n{_VIEW}\n</style>\n{_main(data, True)}\n")


def write_json(root, data: dict) -> Path:
    """감사매니저 · 브리핑이 읽는 현황.json(<감사 루트>/_감사매니저/현황.json)."""
    p = Path(root).resolve() / MANAGER_DIR / "현황.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    slim = {k: v for k, v in data.items() if k != "log"}
    p.write_text(json.dumps(slim, ensure_ascii=False, indent=1), encoding="utf-8")
    return p


def write_status(root, today: str | None = None) -> Path:
    data = collect(root, today)
    p = Path(root).resolve() / "_현황.html"
    p.write_text(render(data), encoding="utf-8")
    write_json(root, data)
    return p


def write_publish(root, today: str | None = None, cwd=None) -> Path:
    """게시용 파일을 쓴다. 회사 세션에서 돌리면 그 회사 폴더 _작업 아래에 둔다(세션의 작업 폴더 안이라 올릴 수 있다)."""
    case = find_case(cwd) if cwd else None
    p = (case / "_작업" / "현황_게시.html") if case else Path(root).resolve() / PUBLISH_NAME
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(render_publish(collect(root, today)), encoding="utf-8", newline="\n")
    return p


def _mark(root) -> dict:
    try:
        d = json.loads((Path(root) / ROOT_MARK).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        d = {}
    return d if isinstance(d, dict) else {}


def get_publish_url(root, key: str = URL_KEY) -> str:
    return str(_mark(root).get(key) or "")


def set_publish_url(root, url: str, key: str = URL_KEY) -> None:
    if not URL_OK.fullmatch(url or ""):
        raise ValueError("claude.ai 아티팩트 주소가 아닙니다")
    d = _mark(root)
    d[key] = url
    (Path(root) / ROOT_MARK).write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
