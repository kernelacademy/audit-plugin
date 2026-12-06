"""다음에 할 일. 감사 루트와 회사 폴더의 파일만 보고, 회계사가 다음에 칠 문장 한 줄을 정한다(2026-12-05).

설치 · 새회사 · 점검 · next · 현황 · 세션 시작 훅이 모두 이 모듈의 같은 줄을 찍는다. 12-04 강의 현장에서 설치 뒤 무엇을 할지,
회사를 만든 뒤 자료를 어디에 넣고 무슨 말을 할지가 화면에 없어 흐름이 끊겼다(M 패치). 0.4.20 의 설치 · 새회사 「다음」 줄도
여기로 옮겨 한 곳에서 나오게 했다(0.4.22).
"""
from __future__ import annotations

import re
from pathlib import Path

from facts import last_mark, new_received, received_files
from paths import CONTEXT_DIR, case_info, list_cases, say

GUIDE_DIR = "조서가이드"
KICPA_DIR = "한공회서식"
OLD_PRIOR_DIR = "전기조서"          # 0.4.18 까지 설치가 만들던 자리. 엔진은 읽지 않는다
PRIOR_REL = "00 받은자료/전기"      # 엔진(PBC요청자료)이 전기 감사보고서 · 전기조서를 읽는 자리
README_NAMES = {"넣는법.md", "desktop.ini", ".ds_store"}


def _files(folder: Path) -> list[Path]:
    if not folder.is_dir():
        return []
    return [p for p in folder.rglob("*") if p.is_file() and p.name.lower() not in README_NAMES
            and not p.name.startswith("~$")]


def _has(folder: Path) -> bool:
    return bool(_files(folder))


def context_state(root) -> dict:
    ctx = Path(root) / CONTEXT_DIR
    return {"guide": len(_files(ctx / GUIDE_DIR)), "kicpa": len(_files(ctx / KICPA_DIR)),
            "old_prior": len(_files(ctx / OLD_PRIOR_DIR)),
            "guide_dir": ctx / GUIDE_DIR, "kicpa_dir": ctx / KICPA_DIR, "old_prior_dir": ctx / OLD_PRIOR_DIR}


def _dsd(case: Path) -> bool:
    base = case / "00 받은자료"
    return base.is_dir() and any(p.suffix.lower() == ".dsd" for p in base.rglob("*"))


def _wtb(case: Path) -> bool:
    done = case / "8000 감사완결"
    return done.is_dir() and any(p.is_file() and not p.name.startswith("~$") for pat in ("8100B/*.xlsx", "WTB_*.xlsx", "**/WTB_*.xlsx")
                                 for p in done.glob(pat))


def _tb(case: Path) -> bool:
    """회사제시 시산표가 들어왔는지. 파일 이름에 「시산」 또는 TB 가 든 파일이 받은자료 어디든 있으면 왔다고 본다."""
    return any(("시산" in p.name or re.search(r"(?i)(^|[^a-z])tb([^a-z]|$)", p.stem))
               for p in _files(case / "00 받은자료") if PRIOR_REL.split("/")[-1] not in p.relative_to(case / "00 받은자료").parts)


def case_next(case) -> dict:
    """회사 폴더 하나의 다음 할 일: {step, say, where?, note?}. say 는 회계사가 그대로 칠 문장."""
    case = Path(case)
    if received_files(case) == 0:
        return {"step": "받은자료 넣기", "where": str(case / "00 받은자료"),
                "say": "자료 넣었어. 받은자료 확인하고 요청자료 목록 만들어줘",
                "note": f"회사가 준 파일을 종류별 폴더(회사제시 · 분개장 · 명세서 · 계약서 · 의사록 등)에 넣습니다. "
                        f"전기 감사보고서 · 전기조서는 {PRIOR_REL} 에 넣습니다"}
    if not (case / "_색인" / "시작자료.json").is_file():
        return {"step": "수령확인 · 요청자료 목록", "say": "받은자료 확인하고 요청자료 목록 만들어줘"}
    if last_mark(case) and new_received(case):
        return {"step": "새 자료 수령확인", "say": "자료 더 들어왔어. 수령확인해줘"}
    if not _wtb(case) and not _tb(case):
        # 12-07 시나리오 5차: 시산표가 오기 전에 정산표를 권했다
        return {"step": "회사제시 시산표 받기", "where": str(case / "00 받은자료" / "회사제시"),
                "say": "자료 더 들어왔어. 수령확인해줘",
                "note": "정산표는 시산표가 온 뒤에 만듭니다. 빠진 자료 요청은 「빠진 자료 다시 요청 메일 써줘」"}
    if not _wtb(case):
        return {"step": "정산표", "say": "정산표 만들어줘"}
    if _has(case / "00 받은자료" / "분개장") and not _has(case / "3000 위험대응" / "3600-JET"):
        return {"step": "분개 테스트", "say": "분개 테스트 돌려줘"}
    if not _has(case / "4000 계정별"):
        return {"step": "계정별 조서 초안", "say": "계정별 조서 초안 만들어줘"}
    if not _has(case / "_작업" / "절차점검"):
        return {"step": "절차 점검", "say": "4000 조서 절차 점검해줘"}
    if _dsd(case) and not _has(case / "_작업" / "DSD푸팅"):
        return {"step": "DSD 푸팅", "say": "회사가 준 dsd 푸팅해줘"}
    if not _has(case / "8000 감사완결" / "현금흐름표"):
        return {"step": "현금흐름표", "say": "현금흐름표 만들어줘"}
    return {"step": "현황 · 브리핑", "say": f"{say('현황')} 으로 현황을 보고 감사매니저에게 「감사 브리핑」 을 받습니다"}


def case_next_line(case) -> str:
    n = case_next(case)
    name = case_info(case)["company"]
    if n.get("where"):
        return f"다음  {name}: {n['step']}. {n['where']} 에 넣은 뒤 「{n['say']}」. {n['note']}"
    if n["step"] == "현황 · 브리핑":
        return f"다음  {name}: {n['say']}"
    return f"다음  {name}: {n['step']}. 「{n['say']}」"


def context_lines(root) -> list[str]:
    """맥락 폴더에서 고칠 것. 없으면 빈 목록."""
    st = context_state(root)
    out = []
    if not st["guide"]:
        out.append(f"맥락  조서 가이드 없음. {say('설치')} 를 다시 돌리면 기본 가이드가 들어갑니다")
    if st["old_prior"]:
        out.append(f"맥락  {st['old_prior_dir']} 에 파일 {st['old_prior']}개. 전기조서는 회사 자료입니다. "
                   f"<회사>/<연도> 기말감사/{PRIOR_REL} 로 옮겨 주십시오. 엔진은 그 폴더만 읽습니다")
    return out


def root_next_lines(root) -> list[str]:
    """감사 루트의 다음 할 일. 설치 · 점검 · next · 감사 루트 세션 시작이 같은 줄을 낸다."""
    cases = list_cases(root)
    out = context_lines(root)
    if not cases:
        out.append(f"다음  첫 회사 만들기. {say('새회사')} <회사 이름> <결산일 YYYY-MM-DD> [작년 감사 폴더] 로 만듭니다. "
                   f"전기 감사보고서 · 전기조서는 그 회사 <연도> 기말감사/{PRIOR_REL} 에 넣습니다. "
                   "조서 가이드와 한공회 서식은 _맥락 에 깔려 있습니다")
        return out
    out += [case_next_line(c) for c in cases]
    out.append("회사 일은 회사 폴더(<회사>/<연도> 기말감사)에서 새 세션을 열어 합니다")
    if len(cases) > 1 or any(case_next(c)["step"] not in ("받은자료 넣기", "현황 · 브리핑") for c in cases):
        out.append("한 번에  「감사 전 건 돌려줘」 라고 하면 감사매니저가 회사마다 남은 단계를 이어서 돌립니다")
    return out


def after_newcase(case: Path, prior=None) -> str:
    """새회사 바로 뒤 안내(0.4.20 「다음」 줄, 0.4.21 작년 감사 폴더). 끝에 그 회사의 다음 단계 문장을 붙인다."""
    case = Path(case)
    first = (f"작년 감사 폴더({prior})에서 전기 감사보고서 · 정산표 · 조서 · 작년 요청 목록을 {PRIOR_REL} 로 복사합니다. "
             "무엇을 옮길지 모르면 그 세션에서 「작년 자료 뭐 옮겨야 돼」 라고 하면 표로 알려 줍니다. " if prior else
             "작년 감사 폴더가 있으면 그 회사 CLAUDE.md 의 「작년 감사 폴더」 줄에 경로를 적습니다. ")
    n = case_next(case)
    return (f"Claude 앱 Code 탭에서 {case} 로 새 세션을 열고 폴더 신뢰를 승인합니다. " + first +
            "받은자료는 00 받은자료 아래에 넣습니다(전기 감사보고서 · 전기조서는 전기, 회사제시 시산표 · 재무제표는 회사제시, 분개장은 분개장). "
            f"넣은 뒤 그 세션에서 「{n['say']}」 라고 합니다")
