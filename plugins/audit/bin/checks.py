"""설치 점검. 항목마다 (통과 여부, 이름, 고칠 방법). 통과 여부가 None 이면 「확인 전」: 아직 볼 수 없거나 없어도 되는 것이라 실패로 세지 않는다(0.4.22)."""
from __future__ import annotations

import importlib.util
import json
import shutil
import sys
from pathlib import Path

from nextstep import PRIOR_REL, context_state
from paths import CONTEXT_DIR, LOG, ROOT_MARK, as_plugin, base_dir, case_info, list_cases, say, skills_dir

SKILLS_REQUIRED = ("PBC요청자료", "분개테스트", "DSD푸팅", "감사대시보드", "CF현금흐름표", "수령확인", "4000절차점검",
                   "WTB정산표")
# 함께 싣는 스킬(PBC요청자료 · 분개테스트 · DSD푸팅 · CF현금흐름표 · WTB정산표)의 requirements.txt 에서 시험용(pytest)을 뺀 것. {import 이름: pip 패키지}
PIP_MODULES = {"openpyxl": "openpyxl", "yaml": "pyyaml", "jsonschema": "jsonschema", "docx": "python-docx",
               "fitz": "pymupdf", "xlrd": "xlrd", "pandas": "pandas"}
PYTHON_FIX = "python.org 설치 프로그램에서 Add python.exe to PATH 를 켜고 다시 설치합니다"


def _python_check() -> tuple[bool, str, str]:
    """스킬 명령은 `python ...` 으로 돈다. PATH 에 없거나 Microsoft Store 바로가기(WindowsApps)면 실패."""
    exe = shutil.which("python")
    ok = bool(exe) and "windowsapps" not in exe.lower()
    return ok, "python 명령", exe if ok else f"{exe or 'PATH 에 없음'}. {PYTHON_FIX}"


def _modules_check(modules: dict) -> tuple[bool, str, str]:
    lack = [pkg for mod, pkg in modules.items() if importlib.util.find_spec(mod) is None]
    return (not lack, "파이썬 패키지",
            "" if not lack else f"빠짐 {' · '.join(lack)}. python -m pip install {' '.join(lack)} 로 설치합니다")


def _deny_ok(settings: Path) -> bool:
    try:
        deny = json.loads(settings.read_text(encoding="utf-8"))["permissions"]["deny"]
    except (OSError, KeyError, TypeError, json.JSONDecodeError):
        return False
    return any(r.startswith("Edit(//") and "00 받은자료" in r for r in deny)


def _skills(plugin_root) -> Path:
    """스킬만 설치한 배포본에서 자기 폴더를 물으면 형제 폴더, 그 밖에는(플러그인 · 시험) plugin_root/skills."""
    if not as_plugin() and Path(plugin_root).resolve() == base_dir():
        return skills_dir()
    return Path(plugin_root) / "skills"


def run_checks(plugin_root, root, modules: dict | None = None) -> list[tuple[bool | None, str, str]]:
    r: list[tuple[bool | None, str, str]] = [(sys.version_info >= (3, 11), "파이썬 3.11 이상", sys.version.split()[0]),
                                      _python_check(), _modules_check(PIP_MODULES if modules is None else modules)]
    for s in SKILLS_REQUIRED:
        try:
            folder = json.loads((Path(plugin_root) / "스킬-이름표.json").read_text(encoding="utf-8")).get(s, s)
        except (OSError, ValueError):
            folder = s
        ok = (_skills(plugin_root) / s / "SKILL.md").is_file() or (_skills(plugin_root) / folder / "SKILL.md").is_file()
        r.append((ok, f"스킬 {s}", "" if ok else ("플러그인을 다시 설치해 주십시오" if as_plugin() else "스킬 묶음을 다시 설치해 주십시오")))
    root_ok = bool(root) and all((Path(root) / x).exists() for x in (ROOT_MARK, "CLAUDE.md", CONTEXT_DIR))
    r.append((root_ok, "감사 루트", str(root) if root_ok else f"{say('설치')} 로 만들어 주십시오"))
    if not root_ok:
        return r
    ctx = context_state(root)
    r.append((bool(ctx["guide"]), "맥락 조서 가이드", f"{ctx['guide']}개" if ctx["guide"]
              else f"{ctx['guide_dir']} 가 비었습니다. {say('설치')} 를 다시 돌리면 기본 가이드가 들어갑니다"))
    r.append((True if ctx["kicpa"] else None, "맥락 한공회 서식", f"{ctx['kicpa']}개" if ctx["kicpa"]
              else f"없음. {say('설치')} 를 다시 돌리면 들어갑니다(없어도 진행됩니다)"))
    if ctx["old_prior"]:
        r.append((None, "맥락 전기조서(옛 자리)", f"{ctx['old_prior_dir']} 에 파일 {ctx['old_prior']}개. 전기조서는 회사 자료라 "
                  f"<회사>/<연도> 기말감사/{PRIOR_REL} 로 옮겨 주십시오. 엔진은 그 폴더만 읽습니다"))
    cases = list_cases(root)
    r.append((True, "회사 폴더", f"{len(cases)}곳" if cases else f"아직 없음. {say('새회사')} 로 만듭니다"))
    for case in cases:
        name = case_info(case)["company"]
        ok = _deny_ok(case / ".claude" / "settings.json")
        r.append((ok, f"{name} 권한 파일", "" if ok else f"{say('설치')} 를 다시 돌려 주십시오"))
        prior = case / PRIOR_REL
        has_prior = prior.is_dir() and any(p.is_file() for p in prior.rglob("*"))
        r.append((True if has_prior else None, f"{name} 전기 자료", "" if has_prior
                  else f"없음. 전기 감사보고서 · 전기조서를 {prior} 에 넣습니다(초도감사면 없어도 됩니다)"))
        log = case / LOG
        if not log.is_file():      # 그 회사 폴더에서 세션을 연 적이 없다. 감사 루트에서 돌린 점검이 실패로 끝나지 않게 한다(12-04 현장)
            r.append((None, f"{name} 훅 기록", f"{case} 에서 세션을 처음 열면 확인됩니다"))
            continue
        ok = '"kind": "시작"' in log.read_text(encoding="utf-8")
        r.append((ok, f"{name} 훅 기록", "" if ok else f"{case} 에서 세션을 한 번 열어 주십시오. 그래도 실패하면 python 이 PATH 에 있는지 봅니다"))
    return r
