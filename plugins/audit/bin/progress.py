"""AI감사팀 화면의 「감사 진척」 데이터(0.4.24). hub.py progress 가 부른다. 회사 폴더의 색인 · 조서 파일 · 진행메모만 읽는다(받은자료 원본은 읽지 않는다).

판정 규칙(화면 범례와 같다)
- 조서 하나의 AI 작성 수준: 없음 0 · AI 초안 40 · AI 초안 + 엔진 검산 통과 70 · 회계사 확인 100
- 단계 완성도 = 그 단계에 든 조서 점수의 평균. 자료 수령은 받음 / (받음 + 빠짐)
- 전체 진척 = 단계 완성도의 단순 평균(단계마다 같은 무게)
- 계정별 조서 범위 = 정산표 최종 금액이 수행중요성 이상인 표시과목이 든 영역 + 4000CL(조서가이드 2절)
"""
import datetime
import hashlib
import json
import re
from pathlib import Path

import nextstep
import status
from paths import list_cases

SC = {"none": 0, "ai": 40, "check": 70, "ok": 100}

# 표시과목 → 4000 영역(조서가이드 2절 표). 위에서부터 먼저 맞는 것
AREA_RULES = [
    ("4000SAJ", r"지분법"), ("4000T", r"법인세"), ("4000A", r"현금|예금|금융상품|미수수익"),
    ("4000C", r"매출채권|외상매출|받을어음"), ("4000E", r"재고|상품|제품|원재료"),
    ("4000G", r"비품|시설|기계|건물|토지|차량운반|공구|구축물|유형|감가상각누계"),
    ("4000H", r"산업재산|소프트웨어|(?<!연구)개발비|영업권|무형"), ("4000I", r"보증금|장기대여"),
    ("4000BBDD", r"차입금|사채"), ("4000AA", r"매입채무|외상매입|지급어음"),
    ("4000EE", r"급여|상여|퇴직"), ("4000CC", r"미지급|예수금|선수금|선수수익"),
    ("4000D", r"선급|부가세대급|미수금|가지급"), ("4000GG", r"자본금|잉여금|결손금|발행초과|주식매수|자본조정"),
    ("4000P", r"매출$|매출액|구독매출|수익$"), ("4000Q", r"매출원가|제조원가"),
    ("4000S", r"이자|외환|외화|잡이익|잡손실|처분"), ("4000R", r"."),
]
AREA_NAME = {"4000A": "현금 · 금융상품", "4000C": "매출채권", "4000D": "기타유동자산", "4000E": "재고자산",
             "4000G": "유형자산", "4000H": "무형자산", "4000I": "기타비유동자산", "4000SAJ": "지분법투자",
             "4000AA": "매입채무", "4000BBDD": "차입금", "4000CC": "기타유동부채", "4000EE": "급여 · 퇴직급여",
             "4000GG": "자본", "4000P": "매출", "4000Q": "매출원가", "4000R": "판매비와관리비",
             "4000S": "기타손익", "4000T": "법인세", "4000CL": "우발부채 · 약정"}


def area_of(name):
    for code, pat in AREA_RULES:
        if re.search(pat, name):
            return code
    return "4000R"


def files_in(case, rel):
    d = case / rel
    return [p for p in d.rglob("*") if p.is_file() and not p.name.startswith("~$")] if d.is_dir() else []


def wp_file(case, folder, no):
    if no == "8100B":  # 정산표 정본은 WTB_<회사>_<결산일>.xlsx (8100B_정산표_표준조서 는 표준조서용 사본)
        w = [p for p in files_in(case, "8000 감사완결/8100B") if p.name.startswith("WTB_") and p.suffix == ".xlsx"]
        if w:
            return w[0]
    for p in files_in(case, folder):
        if p.name.startswith(no + "_") or p.name.startswith(no + "-") and no.endswith("JET"):
            return p
        if no == "3600-JET" and "3600-JET" in str(p):
            return p
    return None


def wp_score(case, wp, checked=()):
    if wp["no"] in checked:
        return "check"
    return "ai" if wp_file(case, wp["folder"], wp["no"]) else "none"


def memo_sections(case):
    m = case / "진행메모.md"
    t = m.read_text(encoding="utf-8") if m.is_file() else ""
    def sec(h):
        m = re.search(r"## " + h + r"\n(.*?)(?=\n## |\Z)", t, re.S)
        return m.group(1) if m else ""
    todo = [re.sub(r"^- \[ \] ", "", l).strip() for l in sec("남은 일").splitlines() if l.startswith("- [ ]")]
    decide = [l[2:].strip() for l in sec("회계사가 정할 것").splitlines() if l.startswith("- ")]
    decide = [d for d in decide if not any(d[:14] == x[:14] for x in todo)]  # 남은 일과 같은 줄은 한 번만
    return todo, decide


STAGE_KEYS = [  # 진행메모 줄을 단계에 붙이는 낱말
    ("pbc", r"요청 메일|요청자료|빠진 자료|회사명"), ("wtb", r"정산표|분개장 대사|표시과목"),
    ("pm", r"수행중요성"), ("acct", r"4000|매출|표본|선청구"), ("ana", r"2120A|위험 수준|계속기업|분석적"), ("pm", r"중요성"), ("jet", r"분개 테스트"),
    ("risk", r"의사록|차입|담보|종속기업"),
]


def stage_of(text):
    for k, pat in STAGE_KEYS:
        if re.search(pat, text):
            return k
    return "etc"


def build(case, info):
    case = Path(case)
    row = next(c for c in info["cases"] if Path(c["path"]) == case)
    name = row["name"].split(" ")[0]
    wps = json.loads((case / "_색인/조서목록.json").read_text(encoding="utf-8"))["workpapers"]
    pmj = case / "_색인/수행중요성.json"
    pm = json.loads(pmj.read_text(encoding="utf-8")) if pmj.is_file() else {}
    wtbv = next(iter(files_in(case, "8000 감사완결/8100B")), None)
    vj = [p for p in files_in(case, "8000 감사완결/8100B") if p.name.startswith("검증_WTB")]
    v = json.loads(vj[0].read_text(encoding="utf-8")) if vj else {}
    wtb_pass = v.get("시산표 읽기") == "PASS" and v.get("차대 검산") == "PASS" and "PASS" in str(v.get("엑셀", ""))
    nxt = nextstep.case_next(case)
    todo, decide = memo_sections(case)
    pbc = row["pbc"]

    kind = json.loads((case / "_색인/감사건.json").read_text(encoding="utf-8")).get("engagement_kind")
    if "초도" in str(kind) or (case / "_작업/엔진판/이전판/1101A_계약전위험평가표_계속.xlsx").is_file():
        wps = [w for w in wps if w["no"] != "1101A"]
    by = {w["no"]: w for w in wps}
    def group(nos, checked=()):
        items = []
        for no in nos:
            w = by.get(no)
            if not w:
                continue
            s = wp_score(case, w, checked)
            f = wp_file(case, w["folder"], no)
            items.append({"no": no, "name": w["name"], "lv": s, "file": str(f.relative_to(case)).replace("\\", "/") if f else ""})
        return items

    checked = set()
    if wtb_pass:
        checked.add("8100B")
    stages = []

    def add(key, title, items=None, pct=None, state=None, note="", say=""):
        if items is not None and pct is None:
            pct = round(sum(SC[i["lv"]] for i in items) / len(items)) if items else 0
        if state is None:
            state = "todo" if not pct else ("ok" if pct >= 100 else "check" if pct >= 70 else "ai")
        stages.append({"key": key, "title": title, "pct": pct, "state": state, "note": note, "say": say,
                       "items": items or [],
                       "open": [t for t in todo + decide if stage_of(t) == key]})

    # 1 계약 · 요청자료
    add("pbc", "계약 · 요청자료(1000)", group([w["no"] for w in wps if w["folder"] == "1000 감사계약"]),
        note="PBC · 1100 · 1200 은 AI 초안, 기입란(노란 칸)은 회계사 입력 전")
    # 2 자료 수령
    got, miss = pbc.get("받음", 0), pbc.get("빠짐", 0)
    add("recv", "자료 수령", pct=round(got / (got + miss) * 100) if got + miss else 0,
        state="wait" if miss else "ok",
        note=f"받음 {got} · 빠짐 {miss}" + (f" · 해당 없음 후보 {pbc['해당 없음 후보']}" if pbc.get("해당 없음 후보") else "") + (f" · 보고 단계에 받을 것 {pbc['보고 단계에 받음']}" if pbc.get("보고 단계에 받음") else "")
        + " · 요청 메일 초안은 아직 보내지 않음")
    # 3 정산표
    nwarn = len(json.loads(json.dumps(v.get("확인할 계정", []))) if isinstance(v.get("확인할 계정"), list) else 0)
    jd = v.get("분개장") or {}
    ndiff = len(jd.get("차이 계정", [])) if isinstance(jd, dict) else 0
    add("wtb", "정산표(8100B)", group(["8100B"], checked),
        note=("엔진 검산 PASS(시산표 읽기 · 차대 · 엑셀 대조)" if wtb_pass else "검산 결과 없음")
        + f" · 엔진이 확인하라고 한 계정 {nwarn}개" + (f" · 분개장 대사 차이 {ndiff}계정" if ndiff else " · 분개장 없어 대사 안 함")
        + (" · 전기 칸 비어 있음" if not any(files_in(case, "00 받은자료/전기")) else ""))
    # 4 분석적 검토
    ana = group(["2120A"])
    memo = (case / "2000 위험평가/사전분석_메모.md").is_file()
    add("ana", "위험평가 분석적 검토(2120A)", ana,
        note=("사전분석 메모 · 2120A 초안 있음, 위험 수준은 회계사 판단 전" if memo else "아직 안 함"))
    # 5 중요성
    pmst = nextstep._materiality(case)
    pf = wp_file(case, "2000 위험평가", "2700A")
    pm_items = [{"no": "2700A", "name": "중요성", "lv": {"확정": "ok", "임시": "ai", "없음": "ai" if pf else "none"}[pmst],
                 "file": str(pf.relative_to(case)).replace("\\", "/") if pf else "", "why": "수행중요성 " + format(pm["pm"], ",") + "원 회계사 확정" if pmst == "확정" else ""}]
    add("pm", "중요성(2700A)", pm_items, pct={"확정": 100, "임시": 40, "없음": 0}[pmst],
        state={"확정": "ok", "임시": "ai", "없음": "todo"}[pmst],
        note={"확정": "회계사 확정(_색인/수행중요성.json)", "임시": "엔진 임시값, 회계사 확정 전", "없음": "아직 계산 안 함"}[pmst])
    # 6 위험평가 나머지
    rest = [w["no"] for w in wps if w["folder"] == "2000 위험평가" and w["no"] not in ("2120A", "2700A")]
    ri = group(rest)
    have = [i["no"] for i in ri if i["lv"] != "none"]
    add("risk", "위험평가 나머지(2100 · 2110 · 2301 · 2302 · 25xx 통제)", ri,
        note=f"{len(ri)}개 중 {len(have)}개 초안({' · '.join(have) or '없음'}). 감사계획 · 위험 평가표 · 내부통제 이해 조서는 아직 없음")
    # 7 분개 테스트
    has_je = any(files_in(case, "00 받은자료/분개장"))
    jet = group(["3600-JET"])
    add("jet", "분개 테스트(3600-JET)", jet, state=None if has_je or jet and jet[0]["lv"] != "none" else "wait",
        note="분개장 받음, 아직 안 돌림" if has_je else "분개장을 아직 받지 못함")
    # 8 위험대응 나머지
    r3 = [w["no"] for w in wps if w["folder"] == "3000 위험대응" and w["no"] != "3600-JET"]
    add("resp", "위험대응(3100 ~ 3800)", group(r3), note="총괄표 · 외부조회 · 특수관계자 · 계속기업 등")
    # 9 계정별 조서
    acct_items, scope_note = [], ""
    wb_path = next((p for p in files_in(case, "8000 감사완결/8100B") if p.name.startswith("WTB_") and p.suffix == ".xlsx"), None)
    pmv = pm.get("pm") if pmst == "확정" else None
    done_areas = {m.group(1) for p in files_in(case, "4000 계정별") for m in [re.match(r"(4000[A-Z]+)", p.name)] if m}
    if wb_path and pmv:
        import openpyxl
        wb = openpyxl.load_workbook(wb_path, data_only=True, read_only=True)
        big = {}
        for s in ("재무상태표", "손익계산서"):
            for r in wb[s].iter_rows(min_row=5, values_only=True):
                if r[0] and r[1] and isinstance(r[3], (int, float)) and abs(r[3]) >= pmv:
                    big.setdefault(area_of(r[0]), []).append(r[0])
        big.setdefault("4000CL", ["늘 작성"])
        for code in sorted(big, key=lambda c: (c not in done_areas, c)):
            af = [str(p.relative_to(case)).replace("\\", "/") for p in files_in(case, "4000 계정별") if p.name.startswith(code + "_")]
            acct_items.append({"no": code, "name": AREA_NAME.get(code, code), "lv": "ai" if code in done_areas else "none",
                               "why": " · ".join(big[code][:4]), "file": " · ".join(af)})
        scope_note = f"수행중요성 이상 표시과목이 든 영역 {len(acct_items)}개(4000CL 포함) 중 {sum(1 for i in acct_items if i['lv'] != 'none')}개 초안"
    else:
        scope_note = "수행중요성을 정하기 전이라 조서 범위를 아직 정하지 못함"
    add("acct", "계정별 조서(4000)", acct_items, note=scope_note)
    # 10 절차 점검
    add("proc", "4000 절차 점검", pct=100 if files_in(case, "_작업/절차점검") else 0,
        state="ai" if files_in(case, "_작업/절차점검") else "todo", note="계정별 조서마다 실증절차 목록 대조")
    # 11 DSD 푸팅
    dsd = nextstep._dsd(case)
    done_dsd = bool(files_in(case, "_작업/DSD푸팅"))
    add("dsd", "감사보고서 DSD 푸팅", pct=70 if done_dsd else 0, state="ai" if done_dsd else ("todo" if dsd else "wait"),
        note=("회사제시 dsd 받음, 아직 안 돌림" if dsd else "회사제시 dsd 를 아직 받지 못함") if not done_dsd else "엔진 · AI 판정 끝남")
    # 12 현금흐름표
    cf = bool(files_in(case, "8000 감사완결/현금흐름표"))
    add("cf", "현금흐름표", pct=40 if cf else 0, state="ai" if cf else "todo", note="")
    # 13 감사완결
    r8 = [w["no"] for w in wps if w["folder"] == "8000 감사완결" and w["no"] != "8100B"]
    add("close", "감사완결(8100A · 8200 ~ 8820 · DART)", group(r8), note="왜곡표시집계 · 후속사건 · 서면진술 · 감사의견 · 감사보고서")

    nk = {"받은자료 넣기": "recv", "수령확인 · 요청자료 목록": "pbc", "새 자료 수령확인": "recv", "회사제시 시산표 받기": "recv",
          "정산표": "wtb", "분석적 검토(2120A)": "ana", "중요성(2700A)": "pm", "중요성 확정(회계사)": "pm", "분개 테스트": "jet",
          "계정별 조서 초안": "acct", "절차 점검": "proc", "DSD 푸팅": "dsd", "현금흐름표": "cf"}.get(nxt["step"])
    for s in stages:
        if s["key"] == "pm" and pmst == "확정":
            s["open"] = []  # 진행메모 남은 일에 확정 전 줄이 남아 있어도 확정으로 본다
        if s["key"] == nk:
            s["next"] = True; s["say"] = nxt["say"]
    req = [w for w in wps if w.get("required", True)]
    wp_have = sum(1 for w in req if wp_file(case, w["folder"], w["no"]))
    overall = round(sum(s["pct"] for s in stages) / len(stages))
    return {"id": "c" + hashlib.sha1(str(case).encode("utf-8")).hexdigest()[:8], "name": name, "folder": str(case), "fyEnd": row["fy_end"], "kind": json.loads((case / "_색인/감사건.json").read_text(encoding="utf-8")).get("engagement_kind"),
            "overall": overall, "wpHave": wp_have, "wpReq": len(req) + max(0, len([i for i in acct_items]) ),
            "wpReqBase": len(req), "acctReq": len(acct_items), "acctHave": sum(1 for i in acct_items if i["lv"] != "none"),
            "pbcGot": got, "pbcMiss": miss, "missing": row["missing"], "recvFiles": row["files"],
            "next": {"step": nxt["step"], "say": nxt["say"]}, "due": row["due"], "dueDefault": row["due_default"],
            "stages": stages, "at": datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")}


def collect_all(root) -> dict:
    """감사 루트의 회사 전부. 화면 저장소에 넣을 ops(progress/<id> set)와 읽지 못한 회사."""
    info = status.collect(root)
    ops, skipped = [], []
    for i, case in enumerate(list_cases(root), 1):
        try:
            d = build(case, info)
        except (OSError, ValueError, KeyError, StopIteration) as e:
            skipped.append({"folder": str(case), "why": f"{type(e).__name__}: {e}"})
            continue
        d["order"] = i
        ops.append({"op": "set", "path": "progress/" + d["id"], "data": d})
    return {"ops": ops, "skipped": skipped}


def summary_lines(res) -> list[str]:
    out = []
    for o in res["ops"]:
        d = o["data"]
        out.append(f"{d['name']}  조서 {d['wpHave']}/{d['wpReq']} · 자료 받음 {d['pbcGot']} 빠짐 {d['pbcMiss']} · 다음 {d['next']['step']}")
    out += [f"읽지 못함  {s['folder']}  ({s['why']})" for s in res["skipped"]]
    return out
