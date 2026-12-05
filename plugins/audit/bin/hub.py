"""감사에이전트 명령줄: setup · newcase · status · team · board · changes · mark · check."""
from __future__ import annotations

import argparse
import datetime
import json
import re
import sys
import webbrowser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from board import summary, write_board  # noqa: E402
from checks import run_checks  # noqa: E402
from facts import last_mark, mark_received, new_received  # noqa: E402
from paths import base_dir, find_case, find_root, list_cases, say, skill_dir  # noqa: E402
from setup import make_root, new_case, repair_settings  # noqa: E402
from status import get_publish_url, set_publish_url, write_publish, write_status  # noqa: E402
from team import get_team_url, set_team_url, write_team_publish  # noqa: E402

PLUGIN_ROOT = base_dir()
PBC = skill_dir("PBC요청자료") / "scripts" / "run.py"
BAD_NAME_CHARS = set('<>:"/|?*') | {chr(92)}


def _print_checks(plugin_root: Path, root) -> int:
    results = run_checks(plugin_root, root)
    for ok, name, detail in results:
        print(f"{'통과' if ok else '실패'}  {name}  {detail}".rstrip())
    return 0 if all(ok for ok, _, _ in results) else 1


def _bad_company(company: str) -> bool:
    return (not company or company in (".", "..") or company != Path(company).name
            or company[-1] in ". " or any(ch in BAD_NAME_CHARS for ch in company))


def _bad_date(value: str) -> bool:
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return True
    try:
        datetime.date.fromisoformat(value)
    except ValueError:
        return True
    return False


def default_root(cwd: Path) -> Path:
    """감사 루트를 따로 주지 않았고 위쪽에도 없을 때. 회계사가 세션을 연 폴더를 감사 루트로 쓴다(12-05 시나리오 시험:
    빈 「감사실습」 폴더에서 /audit:설치 를 보내면 위쪽 폴더를 셸로 뒤지다 막히고 폴더를 되물었다).
    사용자 폴더 자체 · 플러그인 폴더 · .claude 아래에서 열었으면 사용자 폴더 아래 「감사」 를 쓴다."""
    cwd = Path(cwd).resolve()
    home = Path.home().resolve()
    plug = base_dir().resolve()
    if cwd == home or cwd in home.parents or cwd == plug or plug in cwd.parents or ".claude" in cwd.parts:
        return home / "감사"
    return cwd


def next_after_setup(root: Path) -> str:
    """설치 뒤 회계사가 할 다음 일. 명령 글이 아니라 출력으로 낸다(12-05 시나리오 시험)."""
    cases = list_cases(root)
    if not cases:
        return (f"다음  {say('새회사')} <회사 이름> <결산일 YYYY-MM-DD> 로 첫 회사를 만듭니다. "
                "전기 감사보고서 · 전기조서는 그 회사 <연도> 기말감사/00 받은자료/전기 에 넣습니다. "
                "조서 가이드와 한공회 서식은 _맥락 에 깔려 있습니다")
    return "다음  회사 일은 회사 폴더에서 새 세션을 열어 합니다: " + " · ".join(str(c) for c in cases)


def next_after_newcase(case: Path, prior=None) -> str:
    first = (f"작년 감사 폴더({prior})에서 전기 감사보고서 · 정산표 · 조서 · 작년 요청 목록을 00 받은자료/전기 로 복사합니다. "
             "무엇을 옮길지 모르면 그 세션에서 「작년 자료 뭐 옮겨야 돼」 라고 하면 표로 알려 줍니다. " if prior else
             "작년 감사 폴더가 있으면 그 회사 CLAUDE.md 의 「작년 감사 폴더」 줄에 경로를 적습니다. ")
    return (f"Claude 앱 Code 탭에서 {case} 로 새 세션을 열고 폴더 신뢰를 승인합니다. " + first +
            "받은자료는 00 받은자료 아래에 넣습니다(전기 감사보고서 · 전기조서는 전기, 회사제시 시산표 · 재무제표는 회사제시, 분개장은 분개장). "
            "넣은 뒤 그 세션에서 「요청자료 만들어줘」 라고 합니다")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="hub.py")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("setup")
    s.add_argument("--root")
    n = sub.add_parser("newcase")
    n.add_argument("--root")
    n.add_argument("--company", required=True)
    n.add_argument("--fy-end", required=True)
    n.add_argument("--prior", help="작년 감사 폴더(읽기만 한다. 옮기는 것은 회계사)")
    n.add_argument("--pbc", default=str(PBC))
    t = sub.add_parser("status")
    t.add_argument("--root")
    t.add_argument("--open", action="store_true")
    t.add_argument("--publish", action="store_true", help="아티팩트로 올릴 게시용 파일을 만든다")
    t.add_argument("--set-url", help="게시한 아티팩트 주소를 감사 루트에 적어 둔다")
    m = sub.add_parser("team", help="AI감사팀 화면 게시용 파일")
    m.add_argument("--root")
    m.add_argument("--publish", action="store_true", help="아티팩트로 올릴 게시용 파일을 만든다(기본)")
    m.add_argument("--set-url", help="게시한 AI감사팀 주소를 감사 루트에 적어 둔다")
    b = sub.add_parser("board", help="회사 한 건의 감사대시보드(스킬 · 에이전트 · 회계사 구분)")
    b.add_argument("--case", help="회사 폴더. 없으면 지금 폴더에서 찾는다")
    b.add_argument("--open", action="store_true")
    w = sub.add_parser("changes", help="지난 반영 뒤 새로 들어왔거나 바뀐 받은자료(감사매니저가 회사마다 처음에 본다)")
    w.add_argument("--case", help="회사 폴더. 없으면 지금 폴더에서 찾는다")
    k = sub.add_parser("mark", help="지금 받은자료 목록을 반영기록에 적는다(감사매니저가 회사 하나를 마칠 때)")
    k.add_argument("--case", help="회사 폴더. 없으면 지금 폴더에서 찾는다")
    c = sub.add_parser("check")
    c.add_argument("--root")
    args = p.parse_args(argv)

    if args.cmd == "newcase":
        if _bad_company(args.company):
            print("회사 이름이 비었거나 폴더 이름으로 쓸 수 없는 글자가 있습니다. 경로 구분 글자와 < > : \" | ? * 는 뺍니다.",
                  file=sys.stderr)
            return 2
        if _bad_date(args.fy_end):
            print("결산일은 YYYY-MM-DD 형식으로 적어 주십시오.", file=sys.stderr)
            return 2

    if args.cmd in ("changes", "mark"):
        case = find_case(Path(args.case).expanduser() if args.case else Path.cwd())
        if case is None:
            print("회사 폴더를 찾지 못했습니다. 회사 폴더에서 돌리거나 --case 로 주십시오", file=sys.stderr)
            return 2
        if args.cmd == "changes":
            print(json.dumps({"since": last_mark(case).get("at", ""), "files": new_received(case)},
                             ensure_ascii=False, indent=1))
        else:
            print(json.dumps(mark_received(case, datetime.datetime.now().isoformat(timespec="seconds")),
                             ensure_ascii=False))
        return 0

    if args.cmd == "board":
        case = find_case(Path(args.case).expanduser() if args.case else Path.cwd())
        if case is None:
            print("회사 폴더를 찾지 못했습니다. 회사 폴더에서 돌리거나 --case 로 주십시오", file=sys.stderr)
            return 2
        try:
            page = write_board(case)
        except FileNotFoundError:
            print("감사대시보드 스킬을 찾지 못했습니다. 스킬 묶음을 다시 설치해 주십시오", file=sys.stderr)
            return 2
        print(page)
        print(summary(case))
        if args.open:
            webbrowser.open(page.as_uri())
        return 0

    root = Path(args.root).expanduser().resolve() if args.root else find_root(Path.cwd())
    if args.cmd == "setup":
        root = root or default_root(Path.cwd())
        print(f"감사 루트  {root}")
        for w in make_root(root):
            print(f"만듦  {w}")
        for w in repair_settings(root):
            print(f"권한 파일  {w}")
        code = _print_checks(PLUGIN_ROOT, root)
        print(next_after_setup(root))
        return code
    if root is None:
        print(f"감사 루트를 찾지 못했습니다. --root 로 주거나 {say('설치')} 를 먼저 돌려 주십시오")
        return 2
    if args.cmd == "newcase":
        r = new_case(root, args.company, args.fy_end, args.pbc, args.prior)
        r["다음"] = next_after_newcase(Path(r["case"]), r.get("작년 감사 폴더"))
        print(json.dumps(r, ensure_ascii=False, indent=1))
    elif args.cmd == "status" and args.set_url:
        try:
            set_publish_url(root, args.set_url)
        except ValueError as e:
            print(f"{e}: {args.set_url}", file=sys.stderr)
            return 2
        print(f"게시 주소  {args.set_url}")
    elif args.cmd == "status" and args.publish:
        print(f"게시용 파일  {write_publish(root, cwd=Path.cwd())}")
        print(f"게시 주소  {get_publish_url(root) or '없음'}")
    elif args.cmd == "status":
        page = write_status(root)
        print(page)
        if args.open:
            webbrowser.open(page.as_uri())
    elif args.cmd == "team" and args.set_url:
        try:
            set_team_url(root, args.set_url)
        except ValueError as e:
            print(f"{e}: {args.set_url}", file=sys.stderr)
            return 2
        print(f"게시 주소  {args.set_url}")
    elif args.cmd == "team":
        print(f"게시용 파일  {write_team_publish(root, cwd=Path.cwd())}")
        print(f"게시 주소  {get_team_url(root) or '없음'}")
    elif args.cmd == "check":
        return _print_checks(PLUGIN_ROOT, root)
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    sys.exit(main())
