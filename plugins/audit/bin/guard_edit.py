"""PreToolUse(Edit · Write · NotebookEdit) 훅: 감사 건 폴더의 `00 받은자료` 에 쓰지 못하게 막는다(2026-12-05).

회사 폴더 권한 파일(.claude/settings.json)의 쓰기 금지는 그 폴더에서 연 세션에만 걸린다. 12-04 강의 현장에서 세션이
회사 폴더 한 단계 위에서 열려 금지가 걸리지 않았다. 세션을 어디서 열든 걸리게 훅으로 막는다. 판단할 수 없으면 막지 않는다.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from paths import find_case  # noqa: E402

RECEIVED = "00 받은자료"


def blocked(file_path: str, cwd: str = "") -> bool:
    if not file_path:
        return False
    p = Path(file_path)
    if not p.is_absolute() and cwd:
        p = Path(cwd) / p
    try:
        p = p.resolve()
    except OSError:
        return False
    if RECEIVED not in p.parts:
        return False
    base = Path(*p.parts[:p.parts.index(RECEIVED)])
    return find_case(base) == base      # 감사 건 폴더 바로 아래의 받은자료만 막는다


def main() -> int:
    try:
        sys.stdin.reconfigure(encoding="utf-8")
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    try:
        data = json.load(sys.stdin)
    except Exception:  # noqa: BLE001  훅이 깨져도 작업은 막지 않는다
        return 0
    ti = data.get("tool_input") or {}
    if not blocked(str(ti.get("file_path") or ti.get("notebook_path") or ""), str(data.get("cwd") or "")):
        return 0
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": (
            "00 받은자료 는 회사가 준 원본이라 읽기만 합니다. 고친 판 · 결과물은 _작업 이나 조서 폴더에 씁니다. "
            "회사가 새 판을 주면 회계사가 직접 넣거나, 폴더 경로를 받아 audit:받은자료 명령(hub.py intake)으로 복사합니다."),
    }}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
