"""PreToolUse(Bash · PowerShell) 훅: 감사 폴더의 `_작업` · 받은자료 · 영구조서 파일 내용을 셸로 화면에 쏟는 명령을 막는다(2026-11-30).

명령 출력이 길면 실행 도구가 그 출력을 감사 루트 밖(세션 기록 폴더)에 따로 저장한다. 고객 자료가 감사 루트 밖에 남는다.
도담소프트(가상) 반복 시험에서 정의에 「파일 읽기 도구로 읽는다」 고 적어도 에이전트가 `sed -n` · `head` 로 `_작업` 파일을 찍어
두 번 저장됐다. 그래서 문장이 아니라 훅으로 막는다.

막는 것: cat · type · more · less · head · tail · sed · awk · grep(줄을 찍는 꼴) 가 감사 폴더 파일 경로(`_작업` · `00 받은자료` · `영구조서`)를
읽고, 출력을 파일로 돌리지(`>`) 않은 명령. 건수만 보는 `grep -c` · `-l` · `-q`, `wc` 는 막지 않는다.
PowerShell 은 Get-Content(gc) · Select-String(sls) · Import-Csv · Format-Hex 도 막고, `| Out-File` · `| Set-Content` 로 돌리거나
`| Measure-Object` · `-Quiet` 로 건수만 보면 막지 않는다(0.4.17).
막을 때는 파일 읽기 도구로 읽으라고 알린다. 판단할 수 없으면 막지 않는다.
"""
from __future__ import annotations

import json
import re
import sys

READERS = re.compile(
    r"(?:^|[\s;|&(])(cat|type|more|less|head|tail|sed|awk|grep|rg|findstr"
    r"|get-content|gc|select-string|sls|import-csv|format-hex)(?![\w-])", re.I)
TARGET = re.compile(r"(_작업|00 받은자료|영구조서|_색인[/\\]ocr)")
COUNT_ONLY = re.compile(r"(?:^|\s)-(?:[a-zA-Z]*[clq][a-zA-Z]*)\b")
# PowerShell: 파일로 돌림 · 건수만 봄
PS_TO_FILE = re.compile(r"\|\s*(out-file|set-content|add-content|export-csv)\b", re.I)
PS_COUNT = re.compile(r"\|\s*(measure-object|measure)\b|-quiet\b", re.I)


def blocked(cmd: str) -> bool:
    if not cmd or not TARGET.search(cmd):
        return False
    for part in re.split(r"(?:&&|\|\||;|\n)", cmd):
        part = part.strip()
        m = READERS.search(part)
        if not m or not TARGET.search(part):
            continue
        tool = m.group(1).lower()
        # 파일 이름 목록(ls · find · dir)을 head · tail 로 자르는 것은 내용이 아니다(12-07 시나리오 6차 5단계)
        segs = [s.strip() for s in re.split(r"(?<!\|)\|(?!\|)", part)]
        if (len(segs) > 1 and re.match(r"(ls|find|dir|tree|get-childitem|gci)(?![\w-])", segs[0], re.I) and not READERS.search(segs[0])
                and all(re.match(r"(head|tail|sort|wc|select-object)(?![\w-])", s, re.I) for s in segs[1:])):
            continue
        if re.search(r"(?<![<2&])>\s*[^&\s]", part):       # 출력을 파일로 돌림
            continue
        if tool in ("grep", "rg", "findstr") and COUNT_ONLY.search(part[m.end():]):
            continue
        if part.rstrip().endswith("| wc -l") or re.search(r"\|\s*wc\b", part):
            continue
        if PS_TO_FILE.search(part) or PS_COUNT.search(part):
            continue
        return True
    return False


def main() -> int:
    # Windows 기본 입출력은 cp949 다. Claude Code 는 utf-8 로 주고받으므로 맞추지 않으면 한글 경로가 깨져
    # `_작업` 이 안 잡히고(0.4.16 은 Windows 에서 한 번도 막지 못했다) 막는 글도 깨진다(0.4.17).
    try:
        sys.stdin.reconfigure(encoding="utf-8")
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    try:
        data = json.load(sys.stdin)
    except Exception:  # noqa: BLE001  훅이 깨져도 작업은 막지 않는다
        return 0
    if data.get("tool_name") not in ("Bash", "PowerShell"):
        return 0
    cmd = str((data.get("tool_input") or {}).get("command") or "")
    if not blocked(cmd):
        return 0
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": (
            "감사 폴더 파일(_작업 · 받은자료 · 영구조서)의 내용을 셸로 화면에 내지 않습니다. 긴 출력은 감사 루트 밖에 따로 저장되어 "
            "고객 자료가 남습니다. 파일 읽기 도구(Read, 줄 범위)로 읽거나, 출력을 _작업 파일로 돌린 뒤(> 파일) 파일 읽기 도구로 보십시오. "
            "건수만 볼 때는 grep -c · wc -l 을 씁니다."),
    }}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
