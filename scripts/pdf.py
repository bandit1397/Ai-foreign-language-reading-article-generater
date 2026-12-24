"""out/날짜의 독해와 듣기를 영어·일본어·중국어 PDF 세 개로 묶는다.

사용: python scripts/pdf.py YYYY-MM-DD   → pdf/YYYY-MM-DD_{영어,일본어,중국어}.pdf
      --listening: 듣기만 담은 pdf/YYYY-MM-DD_{언어}_듣기.pdf
듣기 음성 대본은 PDF 안에 파일로 넣는다. 사용자 컴퓨터의 sync_pdf.py가 꺼내 음성을 만든다.
일본어 메일 세 통은 문제끼리, 정답끼리 합쳐 한 파일로 만든다. Chrome 또는 Edge가 필요하다.
"""
import datetime as dt
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from pypdf import PdfWriter

from build import page_name
from plan import ROOT, make_plan

BOOKS = {
    "영어": ("en", "영어 TOEIC", ["en"], '"Malgun Gothic","Noto Sans KR","Noto Sans CJK KR"'),
    "일본어": ("ja", "일본어 JLPT N2", ["ja1", "ja2", "ja3"],
            '"Yu Gothic","Noto Sans CJK JP","Malgun Gothic","Noto Sans KR"'),
    "중국어": ("zh-CN", "중국어 HSK 4급", ["zh"],
            '"Microsoft YaHei","Noto Sans CJK SC","Malgun Gothic","Noto Sans KR"'),
}
SECTIONS = ["문제", "정답표", "문제별 해설", "단어 정리", "이번 회차 출제표"]
CSS = """
@page { size: A4; margin: 16mm 16mm 18mm; @bottom-center { content: counter(page) " / " counter(pages); font-size: 9pt; color: #666 } }
body { font-family: %s, sans-serif; font-size: 10.5pt; line-height: 1.65; color: #111; margin: 0 }
h1 { font-size: 20pt; margin: 0 } .sub { color: #555; margin: 2pt 0 12pt; border-bottom: 1.5pt solid #222; padding-bottom: 8pt }
h2 { font-size: 15pt; margin: 18pt 0 6pt } h3 { font-size: 12pt; margin: 14pt 0 4pt; padding: 3pt 8pt; background: #eef1f5 }
h4 { font-size: 11pt; margin: 12pt 0 3pt } h1, h2, h3, h4 { break-after: avoid }
p { margin: 0 0 8pt; break-inside: avoid; overflow-wrap: anywhere } i { font-style: normal; color: #24548a }
u { text-underline-offset: 3pt } small { color: #555; font-size: 9.5pt } .answers, .book { break-before: page }
.nb { white-space: nowrap }
.words p { columns: 2; column-gap: 10mm; break-inside: auto }
"""


def browser():
    names = ["chrome", "google-chrome", "chromium", "chromium-browser", "msedge"]
    paths = [Path(os.environ.get(v, "/")) / p for v in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")
             for p in ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe")]
    found = [shutil.which(n) for n in names] + [str(p) for p in paths if p.exists()]
    found = [f for f in found if f]
    if not found:
        sys.exit("ERROR Chrome 또는 Edge를 찾을 수 없음")
    return found[0]


def split(page):
    """메일 HTML을 부분별로 나눈다. 정답 앞의 안내와 빈 줄은 새 쪽으로 대신한다."""
    parts = re.split(r"<h2>\d\. ([^<]+)</h2>", page.rsplit("</div>", 1)[0])
    found = dict(zip(parts[1::2], parts[2::2]))
    if list(found) != SECTIONS:
        sys.exit(f"ERROR 메일의 구성이 다름: {list(found)}")
    found["문제"] = found["문제"].split("<hr>")[0]
    found["문제"] = re.sub(r"（＿＿＿）|［ <b>\d+</b> ］|\[<b>\d+</b>\]", r'<span class="nb">\g<0></span>', found["문제"])
    return found


def sections(pages):
    split_pages = [split(p) for p in pages]
    body = ""
    for i, name in enumerate(SECTIONS):
        cls = {"정답표": "answers", "단어 정리": "words"}.get(name, "")
        body += f'<section class="{cls}"><h2>{i + 1}. {name}</h2>{"".join(p[name] for p in split_pages)}</section>'
    return body


def book(day, number, name, lang, title, reading, listening, font):
    body = sections(reading) if reading else ""
    if listening:
        body += (f'<section class="{"book" if reading else ""}"><h1>듣기</h1><p class="sub">음성 파일: {day}_{name}_듣기.mp3 · '
                 f"대본은 정답 뒤의 해설에 있습니다.</p></section>{sections(listening)}")
    return (f'<!doctype html><html lang="{lang}"><meta charset="utf-8"><title>{title} 제{number}회 ({day})</title>'
            f"<style>{CSS % font}</style><h1>{title} 실전문제</h1>"
            f'<p class="sub">제{number}회 · {day} · 문제를 다 푼 뒤 정답을 확인하세요.</p>{body}</html>')


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    only = "--listening" in sys.argv
    day = dt.date.fromisoformat(next(a for a in sys.argv[1:] if a != "--listening"))
    number, exe, target = make_plan(day)["set"], browser(), ROOT / "pdf"
    target.mkdir(exist_ok=True)
    folder, failed = ROOT / "out" / str(day), False
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        for name, (lang, title, mails, font) in BOOKS.items():
            heard = lang[:2] + "l"
            files = [folder / page_name(m) for m in ([heard] if only else mails)]
            missing = [f.name for f in files if not f.exists()]
            if missing:
                print(f"ERROR {name} PDF를 건너뜀: {', '.join(missing)} 없음")
                failed = True
                continue
            pages = [f.read_text(encoding="utf-8") for f in files]
            listening = [folder / page_name(heard), folder / f"{heard}.audio.json", folder / f"{heard}.json"]
            has = all(f.exists() for f in listening)
            if not has:
                print(f"ERROR {name} 듣기가 없어 독해만 넣음")
                failed = True
            heard_pages = [listening[0].read_text(encoding="utf-8")] if has else []
            src, out = Path(tmp) / f"{lang}.html", target / f"{day}_{name}{'_듣기' if only else ''}.pdf"
            src.write_text(book(day, number, name, lang, title, [] if only else pages, heard_pages, font), encoding="utf-8")
            out.unlink(missing_ok=True)
            args = [exe, "--headless", "--disable-gpu", f"--user-data-dir={tmp}/profile", "--no-pdf-header-footer",
                    f"--print-to-pdf={out}", src.as_uri()]
            if hasattr(os, "geteuid") and os.geteuid() == 0:
                args.insert(1, "--no-sandbox")
            subprocess.run(args, check=True, capture_output=True, timeout=90)
            if not out.exists():
                sys.exit(f"ERROR {out.name}이 만들어지지 않음")
            if has:
                pdf = PdfWriter(clone_from=str(out))
                pdf.add_attachment("listening.json", listening[1].read_bytes())
                pdf.add_attachment("source.json", listening[2].read_bytes())
                pdf.write(str(out))
            print(f"OK    {out.relative_to(ROOT).as_posix()} ({out.stat().st_size / 1000:.0f}KB)")
    sys.exit(failed)


if __name__ == "__main__":
    main()
