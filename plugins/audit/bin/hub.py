"""감사에이전트 명령줄: setup · newcase · intake · next · status · team(--progress) · board · changes · mark · check · pm."""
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
from card import CASE_FIELDS, ROOT_FIELDS, empty as card_empty, ensure_root_section, fill_case_from_index, read as card_read, set_case, set_fields  # noqa: E402
from intake import SUBS, intake  # noqa: E402
from facts import last_mark, mark_received, new_received  # noqa: E402
from materiality import confirm_pm, provisional_pm  # noqa: E402
from nextstep import after_newcase, case_next_line, root_next_lines  # noqa: E402
from paths import base_dir, find_case, find_root, list_cases, say, skill_dir  # noqa: E402
from setup import make_root, new_case, repair_settings  # noqa: E402
from status import collect, get_publish_url, set_publish_url, write_publish, write_status  # noqa: E402
from team import get_team_url, set_team_url, write_team_publish  # noqa: E402

PLUGIN_ROOT = base_dir()
PBC = skill_dir("PBC요청자료") / "scripts" / "run.py"
BAD_NAME_CHARS = set('<>:"/|?*') | {chr(92)}


def _print_checks(plugin_root: Path, root) -> int:
    results = run_checks(plugin_root, root)
    word = {True: "통과", False: "실패", None: "확인 전"}
    for ok, name, detail in results:
        print(f"{word[ok]}  {name}  {detail}".rstrip())
    n = [sum(1 for ok, _, _ in results if ok is v) for v in (True, False, None)]
    print(f"점검  통과 {n[0]} · 실패 {n[1]} · 확인 전 {n[2]}(실패로 세지 않습니다)")
    return 0 if n[1] == 0 else 1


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
    """설치 · 점검 뒤 다음 할 일. 줄은 nextstep 한 곳에서 나온다(0.4.22)."""
    return "\n".join(root_next_lines(root))


next_after_newcase = after_newcase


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
    n.add_argument("--received", help="올해 받은자료가 든 폴더. 원본은 두고 00 받은자료 로 복사해 나눈다(0.4.23)")
    n.add_argument("--pbc", default=str(PBC))
    cd = sub.add_parser("card", help="감사 루트 사무소 정보 · 회사 카드 칸을 보이거나 채운다(--show, --set 칸=값)")
    cd.add_argument("--root", help="감사 루트(사무소 정보)")
    cd.add_argument("--case", help="회사 폴더(회사 카드). --root 가 없으면 지금 폴더에서 찾는다")
    cd.add_argument("--set", action="append", default=[], metavar="칸=값")
    cd.add_argument("--ai", action="store_true", help="AI 초안으로 적는다(빈칸 · AI 초안 칸만 고친다)")
    cd.add_argument("--basis", default="", help="AI 초안의 근거 파일")
    cd.add_argument("--show", action="store_true")
    i = sub.add_parser("intake", help="회계사가 준 폴더의 자료를 00 받은자료 로 복사해 나누고 원본과 대조한다(원본은 읽기만)")
    i.add_argument("--case", help="회사 폴더. 없으면 지금 폴더에서 찾는다")
    i.add_argument("--src", required=True, help="자료가 든 폴더")
    i.add_argument("--to", choices=SUBS, help="모두 이 하위 폴더에 넣는다(예: 작년 감사 폴더는 전기)")
    t = sub.add_parser("status")
    t.add_argument("--root")
    t.add_argument("--open", action="store_true")
    t.add_argument("--publish", action="store_true", help="아티팩트로 올릴 게시용 파일을 만든다")
    t.add_argument("--set-url", help="게시한 아티팩트 주소를 감사 루트에 적어 둔다")
    m = sub.add_parser("team", help="AI감사팀 화면 게시용 파일")
    m.add_argument("--root")
    m.add_argument("--publish", action="store_true", help="아티팩트로 올릴 게시용 파일을 만든다(기본)")
    m.add_argument("--set-url", help="게시한 AI감사팀 주소를 감사 루트에 적어 둔다")
    m.add_argument("--progress", action="store_true",
                   help="회사마다 단계 · 조서 진척을 집계해 화면 저장소에 넣을 ops 파일을 쓴다(0.4.24)")
    m.add_argument("--out", help="--progress 결과 파일. 없으면 <감사 루트>/_감사매니저/AI감사팀_진척.json")
    b = sub.add_parser("board", help="회사 한 건의 감사대시보드(스킬 · 에이전트 · 회계사 구분)")
    b.add_argument("--case", help="회사 폴더. 없으면 지금 폴더에서 찾는다")
    b.add_argument("--open", action="store_true")
    w = sub.add_parser("changes", help="지난 반영 뒤 새로 들어왔거나 바뀐 받은자료(감사매니저가 회사마다 처음에 본다)")
    w.add_argument("--case", help="회사 폴더. 없으면 지금 폴더에서 찾는다")
    k = sub.add_parser("mark", help="지금 받은자료 목록을 반영기록에 적는다(감사매니저가 회사 하나를 마칠 때)")
    k.add_argument("--case", help="회사 폴더. 없으면 지금 폴더에서 찾는다")
    c = sub.add_parser("check")
    c.add_argument("--root")
    x = sub.add_parser("next", help="다음에 할 일과 회계사가 칠 문장(회사 폴더에서 돌리면 그 회사, 감사 루트면 전 회사)")
    x.add_argument("--root")
    x.add_argument("--case")
    q = sub.add_parser("pm", help="수행중요성. 회계사가 정한 값이 없으면 전기 재무제표로 임시값을 계산해 적는다(회계사 확인 전)")
    q.add_argument("--case", help="회사 폴더. 없으면 지금 폴더에서 찾는다")
    q.add_argument("--confirm", type=int, help="회계사가 정한 수행중요성(원). 회계사가 대화에서 금액을 말했을 때만 쓴다")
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

    if args.cmd == "intake":
        case = find_case(Path(args.case).expanduser() if args.case else Path.cwd())
        if case is None:
            print("회사 폴더를 찾지 못했습니다. 회사 폴더에서 돌리거나 --case 로 주십시오", file=sys.stderr)
            return 2
        try:
            r = intake(case, Path(args.src).expanduser(), args.to)
        except (FileNotFoundError, ValueError) as e:
            print(e, file=sys.stderr)
            return 2
        print(json.dumps(r, ensure_ascii=False, indent=1))
        print(case_next_line(case))
        return 1 if r["불일치"] else 0

    if args.cmd == "card":
        vals = {}
        for s in args.set:
            if "=" not in s:
                print(f"--set 은 칸=값 으로 적어 주십시오: {s}", file=sys.stderr)
                return 2
            k, v = s.split("=", 1)
            vals[k.strip()] = v.strip()
        if args.root:
            md = Path(args.root).expanduser().resolve() / "CLAUDE.md"
            if not md.is_file():
                print(f"감사 루트 CLAUDE.md 가 없습니다: {md}. 설치를 먼저 돌려 주십시오", file=sys.stderr)
                return 2
            ensure_root_section(md)
            r = set_fields(md, vals, args.ai, args.basis, ROOT_FIELDS) if vals else {}
            fields = ROOT_FIELDS
        else:
            case = find_case(Path(args.case).expanduser() if args.case else Path.cwd())
            if case is None:
                print("회사 폴더를 찾지 못했습니다. 회사 폴더에서 돌리거나 --case 로 주십시오", file=sys.stderr)
                return 2
            md = case / "CLAUDE.md"
            r = set_case(case, vals, args.ai, args.basis) if vals else {}
            fields = CASE_FIELDS
        print(json.dumps({"파일": str(md), **r, "칸": card_read(md, fields), "빈칸": card_empty(md, fields)},
                         ensure_ascii=False, indent=1))
        return 1 if r and r.get("건너뜀") and not r.get("고침") else 0

    if args.cmd == "pm":
        case = find_case(Path(args.case).expanduser() if args.case else Path.cwd())
        if case is None:
            print("회사 폴더를 찾지 못했습니다. 회사 폴더에서 돌리거나 --case 로 주십시오", file=sys.stderr)
            return 2
        got = confirm_pm(case, args.confirm) if args.confirm else provisional_pm(case)
        print(json.dumps(got, ensure_ascii=False, indent=1))
        return 0 if got.get("pm") else 1

    if args.cmd == "next" and not args.root:
        case = find_case(Path(args.case).expanduser() if args.case else Path.cwd())
        if case is not None:
            filled = fill_case_from_index(case)          # 0.4.23 요청자료 엔진이 읽은 업종 · 감사 구분으로 회사 카드 빈칸을 채운다
            if filled:
                print(f"회사 카드  {' · '.join(filled)} 을 요청자료 엔진이 읽은 값으로 채웠습니다(AI 초안, 회계사 확인 전)")
            print(case_next_line(case))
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
        if args.received:
            try:
                r["받은자료 복사"] = intake(r["case"], Path(args.received).expanduser())
            except (FileNotFoundError, ValueError) as e:
                r.setdefault("주의", []).append(f"받은자료를 복사하지 못했습니다: {e}")
        r["다음"] = next_after_newcase(Path(r["case"]), r.get("작년 감사 폴더"), r.get("받은자료 복사"))
        print(json.dumps(r, ensure_ascii=False, indent=1))
        print(case_next_line(r["case"]))
    elif args.cmd == "next":
        print(next_after_setup(root))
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
        print(f"현황 파일  {page}")
        for c in collect(root)["cases"]:     # 경로만 내던 것을 회사마다 상태와 다음 한 줄로(0.4.22)
            print(f"{c['status']}  {c['name']}  {c['reason']}")
            print(f"  {case_next_line(c['path'])}")
        if not list_cases(root):
            print(next_after_setup(root))
        if args.open:
            webbrowser.open(page.as_uri())
    elif args.cmd == "team" and args.set_url:
        try:
            set_team_url(root, args.set_url)
        except ValueError as e:
            print(f"{e}: {args.set_url}", file=sys.stderr)
            return 2
        print(f"게시 주소  {args.set_url}")
    elif args.cmd == "team" and args.progress:
        from progress import collect_all, summary_lines
        res = collect_all(root)
        out = Path(args.out) if args.out else root / "_감사매니저" / "AI감사팀_진척.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(res["ops"], ensure_ascii=False), encoding="utf-8")
        print(f"진척 파일  {out}")
        for line in summary_lines(res):
            print(line)
    elif args.cmd == "team":
        print(f"게시용 파일  {write_team_publish(root, cwd=Path.cwd())}")
        print(f"게시 주소  {get_team_url(root) or '없음'}")
    elif args.cmd == "check":
        code = _print_checks(PLUGIN_ROOT, root)
        print(next_after_setup(root))
        return code
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    sys.exit(main())
