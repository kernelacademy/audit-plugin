# -*- coding: utf-8 -*-
"""PBC요청자료 실행기. 감사 폴더 하나에서 요청자료 목록 · 빠진 자료 · 요청 메일 초안을 만든다.

    python run.py new   <감사 폴더> --company 회사 --fy-end 2025-12-31 [--fy-start 2025-01-01] [--first-year]
    python run.py start <감사 폴더> [--no-ocr]   받은자료를 읽고 요청자료 목록(PBC) · 요청 메일 초안 · 1100 · 1200 · 2100 초안을 만든다
    python run.py text  <PDF>                PDF 쪽마다 글자를 보인다(AI 가 판독 필요 항목을 읽을 때). 스캔본은 start 가 남긴 OCR 저장본을 「OCR 판독(확인 전)」 으로
    python run.py apply <감사 폴더> <patch.json>   AI · 사람 판독(전기 감사인 · 의견 · 강조사항 · 업종)을 넣는다. 숫자는 넣지 못한다
    python run.py next  <감사 폴더>          빠진 자료와 다음 할 일을 다시 정한다(자료가 더 들어온 뒤)
    python run.py mail  <감사 폴더> [--add "<자료>" ... --wp 4000C] [--drop "<자료>"]
                                         지금 빠진 자료로 요청 메일 초안을 다시 쓴다. --add 는 조서를 쓰다 모자란 자료를 더한다(다음 메일에도 남는다)
    python run.py sent  <감사 폴더> 2026-01-21   메일을 보낸 날을 빠진 자료에 적는다(다음 요청은 「다시 요청」 으로 묶인다)

받은자료는 <감사 폴더>/00 받은자료/ 아래 표준 폴더(전기 · 회사제시 · 분개장 · 명세서 · 세무신고 · 의사록 · 계약서 · 잔액증명 …)에 넣는다.
엔진은 판단하지 않는다. 받음 · 빠짐은 파일과 판독 사실로 정하고, 메일은 회계사가 보낸다.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:  # noqa: BLE001
    pass


def _new(a) -> int:
    from audit import folder

    d = folder.scaffold(Path(a.dir), a.company, a.fy_end, "초도감사" if a.first_year else "계속감사", fiscal_year_start=a.fy_start)
    print(f"감사 폴더를 만들었습니다: {d}")
    print("받은자료는 00 받은자료 아래 폴더에 넣습니다: 전기 · 회사제시 · 분개장 · 명세서 · 세무신고 · 의사록 · 계약서 · 잔액증명")
    return 0


def _start(a) -> int:
    from audit import index, start

    d = Path(a.dir)
    r0 = index.read_all(d, use_ocr=not a.no_ocr)
    r = start.build(d)
    c = r["company"]
    print(f"회사 {c['name']} · 업종 {c.get('industry') or '판독 필요'}")
    pr = r.get("prior_report")
    if pr:
        print(f"전기 감사보고서 {pr['path']}: 감사인 {pr.get('auditor') or '판독 필요'} · 의견 {pr.get('opinion') or '판독 필요'}")
    print(f"전기 재무제표 출처: {r.get('prior_fs_basis') or '없음'}")
    got = sum(1 for x in r["pbc"] if x["status"] == "받음")
    print(f"요청자료 {got} / {len(r['pbc'])} 받음 · 빠진 자료 {len(r['missing'])}건")
    for m in r["missing"]:
        print(f"  - {m.get('item') if isinstance(m, dict) else m}")
    if r.get("mail"):
        print(f"요청 메일 초안: {r['mail']}")
    print(f"만든 파일 {len(r['wrote'])}개")
    for p in r["wrote"]:
        print(f"  {p}")
    for p in r0.get("need_ai") or []:
        print(f"  AI 판독 필요(스캔본 · 문서): {p}")
    for w in r["warnings"]:
        print(f"  주의: {w}")
    return 0


def _text(a) -> int:
    from audit import index, ocr, reader

    pages = reader.pdf_text(Path(a.pdf))
    if pages and all(len("".join(t.split())) < index.NO_TEXT_MIN for _, t in pages) and _ocr_text(Path(a.pdf), len(pages)):
        return 0                         # 스캔본인데 start 가 남긴 kordoc OCR 저장본이 있다(2026-11-28)
    empty = 0
    for no, text in pages:
        print(f"--- {no}쪽")
        if len("".join(text.split())) < index.NO_TEXT_MIN:
            empty += 1
            print("(이 쪽은 글자 층이 없습니다. 쪽 그림으로 읽어야 합니다)")
        print(text.rstrip())
    if pages and empty == len(pages):
        print(f"주의: 글자 층이 없는 PDF 입니다(스캔본, {len(pages)}쪽). 쪽 그림으로 읽어 주십시오")
    return 0


def _ocr_text(pdf: Path, n_pages: int) -> bool:
    """글자 층 없는 PDF 의 OCR 저장본(_색인/ocr/<sha 16자>.md)을 쪽마다 보인다. 저장본이 없으면 False.
    표 줄은 칸을 「 | 」 로 잇는다. OCR 숫자 · 날짜는 판독이라 확인 전이다(ocr.py 실측 오독 참고)."""
    from audit import ocr

    md = ocr.find(pdf)
    if md is None:
        return False
    got = ocr.pages_of(md.read_text(encoding="utf-8"))
    print(f"OCR 판독(확인 전): 글자 층이 없는 PDF 라 start 가 kordoc 으로 읽어 둔 저장본을 보입니다({md})")
    print("숫자 · 날짜는 잘못 읽었을 수 있습니다. 조서에 쓰는 값은 쪽 그림과 맞춰 본 뒤 씁니다")
    for no, t in got:
        print(f"--- {no}쪽 (OCR 판독, 확인 전)")
        for r in ocr.rows(t):
            print(" | ".join(c for c in r))
    if len(got) != n_pages:
        print(f"주의: OCR 저장본 쪽 수 {len(got)} 와 PDF 쪽 수 {n_pages} 가 다릅니다. 빠진 쪽은 쪽 그림으로 읽어 주십시오")
    return True


def _apply(a) -> int:
    from audit import index, start

    patch = json.loads(Path(a.patch).read_text(encoding="utf-8"))
    try:
        r = start.apply(Path(a.dir), patch)
    except index.PatchRejected as e:
        print("patch 를 거부했습니다. 아무것도 바꾸지 않았습니다")
        for p in e.problems:
            print(f"  {p}")
        return 1
    print(f"판독을 넣고 조서를 다시 만들었습니다. 만든 파일 {len(r['wrote'])}개")
    pr = r.get("prior_report") or {}
    if pr:
        print(f"전기 감사보고서: 감사인 {pr.get('auditor') or '판독 필요'} · 의견 {pr.get('opinion') or '판독 필요'}")
    return 0


def _next(a) -> int:
    from audit import director, folder

    d = Path(a.dir)
    folder.scan(d, quiet_log=True)
    if not getattr(a, "no_ocr", False):
        # 새로 들어온 스캔 PDF 에도 start 처럼 OCR 저장본을 만든다. 저장본이 있는 것은 다시 돌리지 않는다
        # (2026-11-29 도담: 2회차 스캔본 두 건이 저장본 없이 남아 text 로 읽지 못했다)
        from audit import index, ocr
        docs = json.loads((d / "_색인" / "문서목록.json").read_text(encoding="utf-8"))
        scans, _ = index.no_text_pdfs(d, docs)
        rep = ocr.ensure(d, docs, pdfs=scans)
        if rep["made"]:
            print(f"OCR 저장본을 새로 만든 스캔 PDF {len(rep['made'])}건(판독은 확인 전): " + ", ".join(Path(x).name for x in rep["made"][:5]))
        if rep["warning"]:
            print(f"알림: {rep['warning']}")
    r = director.run(d)
    print(f"단계 {r['stage']} · 빠진 자료 {len(r['missing'])}건")
    for m in r["missing"]:
        print(f"  - {director.item_text(m)}")
    for n, x in enumerate(r["next_actions"], 1):
        print(f"{n}. [{x['who']}] {x['title']}")
    return 0


def _mail(a) -> int:
    from audit import start

    if getattr(a, "add", None) or getattr(a, "drop", None):
        left = start.add_extra(Path(a.dir), a.add or [], a.wp, a.drop or [])
        print(f"더 요청할 자료 {len(left)}건({start.EXTRA})")
    p = start.write_mail(Path(a.dir))
    print(f"요청 메일 초안: {p}" if p else "빠진 자료가 없어 메일 초안을 만들지 않았습니다")
    return 0


def _sent(a) -> int:
    from audit import start

    n = start.mark_requested(Path(a.dir), a.date)
    print(f"빠진 자료 {n}건에 요청한 날 {a.date} 을 적었습니다")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="PBC요청자료")
    sub = ap.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("new", help="감사 폴더를 표준대로 만든다")
    n.add_argument("dir")
    n.add_argument("--company", required=True)
    n.add_argument("--fy-end", required=True)
    n.add_argument("--fy-start", default=None)
    n.add_argument("--first-year", action="store_true", help="초도감사(전기 감사인이 다르거나 처음 감사)")
    n.set_defaults(func=_new)
    s = sub.add_parser("start", help="받은자료를 읽고 요청자료 목록 · 빠진 자료 · 메일 초안을 만든다")
    s.add_argument("dir")
    s.add_argument("--no-ocr", action="store_true", help="스캔 PDF 에 kordoc OCR 을 돌리지 않는다")
    s.set_defaults(func=_start)
    x = sub.add_parser("text", help="PDF 글자 보기")
    x.add_argument("pdf")
    x.set_defaults(func=_text)
    y = sub.add_parser("apply", help="AI · 사람 판독 넣기")
    y.add_argument("dir")
    y.add_argument("patch")
    y.set_defaults(func=_apply)
    for name, fn, h in (("next", _next, "빠진 자료와 다음 할 일"), ("mail", _mail, "요청 메일 초안 다시 쓰기")):
        p = sub.add_parser(name, help=h)
        p.add_argument("dir")
        if name == "next":
            p.add_argument("--no-ocr", action="store_true", help="새 스캔 PDF 에 kordoc OCR 을 돌리지 않는다")
        if name == "mail":
            p.add_argument("--add", action="append", help="조서를 쓰다 모자란 자료(여러 번 줄 수 있다). 「4000P: 자료」 처럼 조서 번호를 앞에 붙이면 자료마다 조서를 적는다")
            p.add_argument("--wp", help="--add 자료를 쓸 조서 번호(예: 4000C)")
            p.add_argument("--drop", action="append", help="받아서 더 요청하지 않을 자료(--add 로 넣은 글 그대로)")
        p.set_defaults(func=fn)
    t = sub.add_parser("sent", help="메일 보낸 날 적기")
    t.add_argument("dir")
    t.add_argument("date")
    t.set_defaults(func=_sent)
    a = ap.parse_args(argv)
    try:
        return a.func(a)
    except Exception as e:  # noqa: BLE001  엔진 오류 문장은 회계사용 안내다
        print(f"멈춤: {type(e).__name__}: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
