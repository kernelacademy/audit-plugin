"""훅 입력을 기록 줄로 바꾸고, 세션 시작 때 넣을 글과 진행메모 확인을 만든다."""
from __future__ import annotations

import re
from pathlib import Path

from paths import skill_name

from facts import case_line
from nextstep import case_next_line, root_next_lines
from paths import MEMO, find_case, find_root, list_cases
from tokens import session_usage


_SKILL_CMD = re.compile(r"""[\\/]([^\\/"'<>|:*?]+)[\\/]scripts[\\/][^\\/"' ]+\.py""")


def to_record(payload: dict, now: str) -> dict | None:
    ev = payload.get("hook_event_name")
    rec = {"t": now, "session": payload.get("session_id") or "", "event": ev}
    if ev == "SessionStart":
        rec.update(kind="시작", detail=payload.get("source") or "")
    elif ev == "UserPromptSubmit":
        rec.update(kind="지시", detail=(payload.get("prompt") or "")[:120])
    elif ev == "PostToolUse":
        tool, ti = payload.get("tool_name") or "", payload.get("tool_input") or {}
        if tool == "Skill":
            # 스킬을 불렀다. 플러그인 스킬은 「audit-agents:수령확인」 꼴이라 뒤쪽 이름만 남긴다
            rec.update(kind="스킬", detail=skill_name(str(ti.get("skill") or "").split(":")[-1]))
        elif tool in ("Bash", "PowerShell"):
            # 스킬 폴더의 스크립트를 돌린 명령만 남긴다(대시보드가 「스킬로 한 일」 을 센다). 그 밖의 명령은 기록하지 않는다
            m = _SKILL_CMD.search(str(ti.get("command") or ""))
            if not m:
                return None
            rec.update(kind="엔진", detail=skill_name(m.group(1)), cmd=str(ti.get("command"))[:160])
        else:
            rec.update(kind="파일", detail=ti.get("file_path") or "")
    elif ev == "Stop":
        rec.update(kind="끝", detail=(payload.get("last_assistant_message") or "")[:200],
                   tokens=session_usage(payload.get("transcript_path")))
    else:
        return None
    return rec


def start_context(cwd) -> str | None:
    case = find_case(cwd)
    if case:
        return (f"[감사에이전트] {case_line(case)}\n{case_next_line(case)}\n"
                f"{MEMO} 의 남은 일과 위 「다음」 줄을 보고 오늘 할 일을 세 줄 안으로 제안한다. 다른 고객사 폴더는 읽지 않는다.\n"
                # 12-07 시나리오 5 · 6차: hub.py 위치를 몰라 회계사에게 「hub.py next 로 확인」 이라고 명령어를 내보였다
                f"한 단계를 마치면 `python \"{Path(__file__).resolve().parent / 'hub.py'}\" next` 를 돌려 나온 「다음」 줄을 "
                "답 끝에 옮긴다. 명령어나 파일 이름을 회계사에게 내보이지 않는다.")
    root = find_root(cwd)
    if not root:
        return None
    here = Path(cwd).resolve()
    if here == root:
        cases = list_cases(root)
        lines = "\n".join(f"- {case_line(c)}  ({c})" for c in cases)
        nxt = "\n".join(root_next_lines(root))
        return (f"[감사에이전트] 감사 루트. 회사 {len(cases)}곳.\n{lines}\n{nxt}\n"
                "위 「다음」 줄을 회계사에게 그대로 안내한다. 다음 단계를 스스로 지어내지 않는다. "
                "회사 일은 그 회사 폴더에서 새 세션을 열라고 경로와 함께 안내한다.")
    if here.parent == root:        # <회사> 폴더(기말감사 한 단계 위)에서 열었다. 12-04 현장에서 아무 안내도 없었다
        mine = [c for c in list_cases(root) if c.parent == here]
        if mine:
            lines = "\n".join(f"- {case_line(c)}  ({c})\n{case_next_line(c)}" for c in mine)
            return (f"[감사에이전트] {here.name} 회사 폴더(감사 건 {len(mine)}개). 이 세션은 감사 건 폴더 한 단계 위에서 열렸다.\n{lines}\n"
                    "위 「다음」 줄을 그대로 안내한다. 이 폴더에서는 그 감사 건 폴더의 권한 파일(한글 출력 설정)이 적용되지 않으니 "
                    "스킬 명령 앞에 PYTHONUTF8=1 을 붙이고, 조서 작업을 길게 할 때는 감사 건 폴더에서 새 세션을 열라고 경로와 함께 알린다.")
    return None


def needs_memo(records: list[dict], session: str) -> bool:
    files = [r.get("detail") or "" for r in records if r.get("session") == session and r.get("kind") == "파일"]
    return bool(files) and not any(f.replace("\\", "/").endswith(MEMO) for f in files)
