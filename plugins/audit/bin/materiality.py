"""수행중요성 임시값(2026-12-05, 0.4.22).

전회사(감사매니저) 첫 실행에서 회계사가 정한 수행중요성이 없으면 표준조서 · 분개테스트 · 표본의 금액 기준 시험이 비었다.
회계사가 정할 때까지 전기 감사보고서(PBC요청자료가 읽어 둔 `_색인/시작자료.json` 의 prior_fs) 금액으로 임시값을 계산해
`_색인/수행중요성.json` 에 「임시 · 회계사 확인 전」 으로 적는다. 전기 재무제표가 없으면 당기 정산표(WTB정산표 스킬의 검증 json
「중요성 기준 금액」, 수정 뒤 최종 금액)로 계산하고 basis 에 「당기 정산표 기준」 이라고 적는다(2026-12-09, 0.4.23). 회계사가 값을 적고 confirmed 를 true 로 바꾸면 그 값을 쓰고
다시 계산하지 않는다.

비율과 벤치마크 고르는 규칙은 감사 엔진 정본 `감사/definitions/methodology.yaml` 의 materiality 와 같다(엔진 정본을 따른다.
이 파일이 새로 정한 비율은 없다). 숫자는 이 코드가 계산하고 식을 basis 에 남긴다.
"""
from __future__ import annotations

import datetime
import json
import math
from pathlib import Path

FILE = Path("_색인") / "수행중요성.json"
START = Path("_색인") / "시작자료.json"
LABEL = "임시 · 회계사 확인 전"

# 감사/definitions/methodology.yaml materiality (2026-12-05 정본 값)
BENCHMARKS = [("법인세비용차감전순이익", 0.05, "기준서 320 A8 예시, 영리 제조업 세전이익 5%"),
              ("매출액", 0.01, "기준서 320 A8 예시, 총수익 1%"),
              ("자산총계", 0.005, "실무 관행 범위의 하단")]
MARGIN_MIN = 0.01          # 세전이익이 매출액의 1% 미만이면 손익분기점 근처라 매출액을 쓴다
PERF_CONTINUING = 0.75     # 계속감사(전기조서가 있음)
PERF_FIRST_YEAR = 0.5      # 전기조서가 없으면 초도감사로 보고 낮은 쪽
TRIVIAL = 0.05
ROUND_TO = 1000


def _floor(v: float) -> int:
    return int(math.floor(v / ROUND_TO) * ROUND_TO)


def _pick(rows: dict, name: str):
    """prior_fs 의 과목 이름에서 벤치마크 금액을 찾는다. 이름이 조금씩 달라(「법인세비용차감전순이익(손실)」 등) 앞부분으로 맞춘다."""
    keys = {"법인세비용차감전순이익": ("법인세비용차감전",), "매출액": ("매출액", "영업수익", "수익(매출액)"),
            "자산총계": ("자산총계",)}[name]
    for k, v in rows.items():
        kk = str(k).replace(" ", "")
        if any(kk.startswith(x) for x in keys) and isinstance(v, (int, float)):
            return float(v)
    return None


def _read(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def current_bases(case) -> dict | None:
    """당기 정산표의 중요성 기준 금액(8000 감사완결/8100B/검증_WTB_*.json). 가장 최근 파일. 없으면 None."""
    hits = sorted((Path(case) / "8000 감사완결" / "8100B").glob("검증_WTB_*.json"), key=lambda p: p.stat().st_mtime)
    for p in reversed(hits):
        b = (_read(p) or {}).get("중요성 기준 금액")
        if b:
            return {**b, "source": str(p.relative_to(case)).replace("\\", "/")}
    return None


def compute(start: dict, current: dict | None = None) -> dict:
    """시작자료.json 으로 임시값을 계산한다. 전기 재무제표가 없으면 current(당기 정산표 기준 금액)로. 계산할 수 없으면 pm 이 None 이고 why 에 까닭."""
    pf = (start or {}).get("prior_fs") or {}
    rows = {**(pf.get("bs") or {}), **(pf.get("is") or {})}
    when = f"전기({pf.get('as_of', '')})"
    if not rows and current:
        rows = {k: current.get(k) for k in ("법인세비용차감전순이익", "매출액", "자산총계")}
        pf = {"source": current.get("source")}
        when = "당기 정산표(수정 뒤 최종, 전기 재무제표 없음)"
    if not rows:
        return {"pm": None, "why": "전기 재무제표 금액이 없고 당기 정산표도 없습니다(전기 감사보고서 · 전기조서를 00 받은자료/전기 에 넣고 요청자료를 다시 돌리거나, 정산표를 먼저 만듭니다)"}
    pbt, rev, ast = (_pick(rows, n) for n, _, _ in BENCHMARKS)
    if pbt and pbt > 0 and (not rev or pbt >= rev * MARGIN_MIN):
        name, base, why = BENCHMARKS[0][0], pbt, "세전이익이 양수"
    elif rev and rev > 0:
        name, base = "매출액", rev
        why = "세전이익이 손실이거나 매출액의 1% 미만" if pbt is not None else "세전이익을 찾지 못함"
    elif ast and ast > 0:
        name, base, why = "자산총계", ast, "세전이익 · 매출액을 쓸 수 없음"
    else:
        return {"pm": None, "why": "재무제표에서 세전이익 · 매출액 · 자산총계를 찾지 못했습니다"}
    pct, pct_basis = next((p, b) for n, p, b in BENCHMARKS if n == name)
    continuing = bool((start or {}).get("prior_workpapers"))
    pr = PERF_CONTINUING if continuing else PERF_FIRST_YEAR
    om = _floor(base * pct)
    pm = _floor(om * pr)
    out = {"pm": pm, "overall": om, "trivial": _floor(om * TRIVIAL), "confirmed": False, "label": LABEL,
           "basis": f"{when} {name} {base:,.0f} × {pct * 100:g}% = 전체 중요성 {om:,}. "
                    f"× {pr * 100:g}%({'계속감사' if continuing else '전기조서 없음, 낮은 쪽 적용'}) = 수행중요성 {pm:,}. "
                    f"고른 까닭: {why}. 백분율 근거: {pct_basis}. 원 단위 {ROUND_TO:,} 아래 버림",
           "source": pf.get("source") or "_색인/시작자료.json prior_fs"}
    prev = (((start or {}).get("prior_workpapers") or {}).get("materiality") or {}).get("performance") or {}
    if prev.get("amount"):
        out["prior_pm"] = {"amount": prev["amount"], "basis": prev.get("basis", ""), "note": "전기 조서의 수행중요성(참고)"}
    return out


def confirm_pm(case, amount: int, by: str = "회계사") -> dict:
    """회계사가 정한 수행중요성을 적는다(confirmed true). 앞서 계산한 임시값은 provisional 로 남겨 근거를 잃지 않는다(2026-12-09)."""
    case = Path(case)
    if not amount or amount <= 0:
        raise ValueError("수행중요성은 0 보다 큰 원 단위 금액이어야 합니다")
    cur = _read(case / FILE) or {}
    prov = cur.get("provisional") or ({k: cur[k] for k in ("pm", "overall", "trivial", "basis", "source") if k in cur} if cur.get("pm") else None)
    out = {"pm": int(amount), "confirmed": True, "label": "회계사 확인", "by": by,
           "at": datetime.datetime.now().isoformat(timespec="seconds"),
           "basis": f"{by} 확정 {int(amount):,}원" + (f". 임시 계산: {prov['basis']}" if prov else "")}
    if prov:
        out["provisional"] = prov
    (case / FILE).parent.mkdir(parents=True, exist_ok=True)
    (case / FILE).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    out["file"] = str(case / FILE)
    return out


def provisional_pm(case) -> dict:
    """회계사가 정한 값이 있으면 그대로, 없으면 임시값을 계산해 파일에 적고 돌려준다."""
    case = Path(case)
    cur = _read(case / FILE)
    if isinstance(cur, dict) and cur.get("confirmed") and cur.get("pm"):
        return {**cur, "label": "회계사 확인"}
    got = compute(_read(case / START) or {}, current_bases(case))
    got["at"] = datetime.datetime.now().isoformat(timespec="seconds")
    if got.get("pm"):
        (case / FILE).parent.mkdir(parents=True, exist_ok=True)
        (case / FILE).write_text(json.dumps(got, ensure_ascii=False, indent=1), encoding="utf-8")
        got["file"] = str(case / FILE)
    return got
