"""지문 3개(out/날짜/{zh,en,ja}.json)를 검사하고 이메일 4통의 HTML을 만든다.

사용: python scripts/build.py YYYY-MM-DD
오류(ERROR)가 하나라도 있으면 메일을 만들지 않고 종료 코드 1로 끝난다.
"""
import datetime as dt
import difflib
import html
import json
import re
import sys
from pathlib import Path

from plan import ROOT, load_history, make_plan

try:
    from pypinyin import Style, pinyin as py
except ImportError:
    py = None

NAMES = {"zh": "중국어 HSK 3~4급", "en": "영어 TOEIC 850", "ja": "일본어 JLPT N2"}
FLAGS = {"zh": "🇨🇳", "en": "🇺🇸", "ja": "🇯🇵"}
CIRCLED = "①②③④"
HANZI = "\u3400-\u9fff"
PUNCT = re.compile(r"[\W_]+")
TONES = str.maketrans("āáǎàēéěèīíǐìōóǒòūúǔùǖǘǚǜ", "aaaaeeeeiiiioooouuuuüüüü")


# ── 발음 검사 ────────────────────────────────────────────────
def readings(ch, toneless):
    found = set(py(ch, style=Style.TONE, heteronym=True)[0])
    found |= {"一": {"yí", "yì"}, "不": {"bú"}, "儿": {"r"}, "谁": {"shéi", "shuí"}}.get(ch, set())
    found |= {r.translate(TONES) for r in found}  # 경성
    if toneless:
        found = {r.translate(TONES) for r in found}
    return "(?:" + "|".join(sorted(map(re.escape, found), key=len, reverse=True)) + ")"


def pinyin_matches(text, reading, toneless=False):
    parts = []
    for ch in PUNCT.sub("", text):
        parts.append(readings(ch, toneless) if re.match(f"[{HANZI}]", ch) else ".*?")
    target = PUNCT.sub("", reading).lower()
    if toneless:
        target = target.translate(TONES)
    return re.fullmatch("".join(parts), target) is not None


def check_pinyin(where, text, reading, errors, warnings):
    if py is None or pinyin_matches(text, reading):
        return
    if pinyin_matches(text, reading, toneless=True):
        warnings.append(f"{where}: 성조 확인 필요 - {text} / {reading}")
    else:
        errors.append(f"{where}: 병음이 원문과 맞지 않음 - {text} / {reading}")


def hiragana(s):
    return "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in s)


def kana_matches(text, reading):
    """원문의 가나는 읽기에 그대로 있어야 하고, 한자·숫자·영문 자리에는 1자 이상이 온다."""
    pattern = ""
    for run in re.findall(r"[ぁ-ゖー]+|[^ぁ-ゖー]+", hiragana(PUNCT.sub("", text))):
        pattern += re.escape(run) if re.match("[ぁ-ゖー]", run) else ".+"
    return re.fullmatch(pattern, hiragana(PUNCT.sub("", reading))) is not None


# ── 내용 검사 ────────────────────────────────────────────────
def check(lang, data, plan, history):
    errors, warnings = [], []
    for key in ("title", "title_ko", "summary_ko"):
        if not str(data.get(key, "")).strip():
            errors.append(f"{lang}: {key} 없음")
    for key in ("topic", "genre"):
        if data.get(key) != plan[key]:
            errors.append(f"{lang}: {key}는 '{plan[key]}'이어야 함")

    sents = data.get("sentences", [])
    if len(sents) != 10:
        errors.append(f"{lang}: 문장이 {len(sents)}개 (10개여야 함)")
    old = [(d, s["text"]) for d, x in history for s in x["sentences"]]
    for i, s in enumerate(sents, 1):
        at = f"{lang} {i}번 문장"
        need = ["text", "ko", "words", "structure", "grammar"]
        if lang != "en":
            need.append("reading")
        missing = [k for k in need if not s.get(k)]
        if missing:
            errors.append(f"{at}: {', '.join(missing)} 없음")
            continue
        for w in s["words"]:
            if not w.get("w") or not w.get("ko") or (lang != "en" and not w.get("r")):
                errors.append(f"{at}: 단어 항목이 불완전함 - {w}")
        if any(not x.get("role") or not x.get("part") for x in s["structure"]):
            errors.append(f"{at}: structure 항목이 불완전함")
        if not s["grammar"].get("point") or not s["grammar"].get("note"):
            errors.append(f"{at}: grammar 항목이 불완전함")
        if lang == "zh":
            check_pinyin(at, s["text"], s["reading"], errors, warnings)
            for w in s["words"]:
                check_pinyin(at + " 단어", w.get("w", ""), w.get("r", ""), errors, warnings)
            joined = PUNCT.sub("", "".join(w.get("w", "") for w in s["words"]))
            if joined != PUNCT.sub("", s["text"]):
                errors.append(f"{at}: words를 이어 붙이면 원문과 같아야 함 - {joined}")
        if lang == "ja":
            for t, r in [(s["text"], s["reading"])] + [(w.get("w", ""), w.get("r", "")) for w in s["words"]]:
                if re.search(f"[{HANZI}ァ-ヶ]", r):
                    errors.append(f"{at}: 읽기는 히라가나만 사용 - {r}")
                elif not kana_matches(t, r):
                    errors.append(f"{at}: 읽기가 원문과 맞지 않음 - {t} / {r}")
        for d, t in old:
            if difflib.SequenceMatcher(None, s["text"], t).ratio() > 0.85:
                errors.append(f"{at}: {d} 지문과 거의 같은 문장 - {t}")
                break

    qs = data.get("questions", [])
    if [q.get("type") for q in qs] != plan["question_types"]:
        errors.append(f"{lang}: 문제 유형은 순서대로 {plan['question_types']}이어야 함")
    if [q.get("answer") for q in qs] != plan["answers"]:
        errors.append(f"{lang}: 정답 번호는 순서대로 {plan['answers']}이어야 함 (보기 순서를 조정)")
    for i, q in enumerate(qs, 1):
        at = f"{lang} 문제 {i}"
        for key in ("stem", "stem_ko", "explanation"):
            if not q.get(key):
                errors.append(f"{at}: {key} 없음")
        for key in ("choices", "choices_ko"):
            c = q.get(key, [])
            if len(c) != 4 or len(set(c)) != 4:
                errors.append(f"{at}: {key}는 서로 다른 4개여야 함")
        if q.get("type") == "빈칸 추론":
            b = q.get("blank") or {}
            n = b.get("sentence", 0)
            if not (1 <= n <= len(sents)) or sents[n - 1].get("text", "").count(b.get("text") or "\0") != 1:
                errors.append(f"{at}: blank.text가 해당 문장에 정확히 한 번 나와야 함")
            elif len(q.get("choices", [])) == 4 and q.get("answer") in (1, 2, 3, 4) \
                    and q["choices"][q["answer"] - 1].strip().lower() != b["text"].strip().lower():
                errors.append(f"{at}: 정답 보기와 blank.text가 달라 원문이 복원되지 않음")
        if q.get("type") == "문장 삽입":
            ins = q.get("insert") or {}
            pos = ins.get("after", [])
            if not ins.get("text") or not ins.get("ko") or len(pos) != 4 or pos != sorted(set(pos)) \
                    or not all(isinstance(p, int) and 1 <= p <= 10 for p in pos):
                errors.append(f"{at}: insert에는 text, ko, 오름차순 문장 번호 4개(after)가 필요함")
    return errors, warnings


# ── 이메일 HTML ──────────────────────────────────────────────
E = html.escape
WRAP = '<div style="font-size:16px;line-height:1.7;max-width:720px">\n%s\n</div>\n'


def title_line(lang, d):
    return (f'<h2>{FLAGS[lang]} {NAMES[lang]} · {E(d["topic"])}</h2>\n'
            f'<p><b>{E(d["title"])}</b><br><small>{E(d["genre"])}</small></p>')


def problem(lang, d):
    texts = [E(s["text"]) for s in d["sentences"]]
    marks = {}
    for q in d["questions"]:
        if q["type"] == "빈칸 추론":
            b = q["blank"]
            texts[b["sentence"] - 1] = E(d["sentences"][b["sentence"] - 1]["text"].replace(
                b["text"], "［＿＿＿＿］"))
        elif q["type"] == "문장 삽입":
            marks = {p: f" <b>[{CIRCLED[k]}]</b>" for k, p in enumerate(q["insert"]["after"])}
    out = [title_line(lang, d)]
    for i, (s, t) in enumerate(zip(d["sentences"], texts), 1):
        if s.get("section"):
            out.append(f'<p><b>▪ {E(s["section"])}</b></p>')
        out.append(f"<p>{i}. {t}{marks.get(i, '')}</p>")
    for i, q in enumerate(d["questions"], 1):
        stem = E(q["stem"])
        if q["type"] == "문장 삽입":
            stem += f'<br>「{E(q["insert"]["text"])}」'
        choices = "<br>".join(f"{CIRCLED[k]} {E(c)}" for k, c in enumerate(q["choices"]))
        out.append(f"<p><b>Q{i}.</b> <small>[{q['type']}]</small> {stem}<br>{choices}</p>")
    return "\n".join(out)


def analysis(lang, d):
    out = [title_line(lang, d), f'<p>{E(d["title_ko"])} — {E(d["summary_ko"])}</p>']
    for i, s in enumerate(d["sentences"], 1):
        rows = "".join(
            f'<tr><td>{E(w["w"])}</td>' + (f'<td>{E(w["r"])}</td>' if lang != "en" else "")
            + f'<td>{E(w["ko"])}</td></tr>' for w in s["words"])
        structure = "<br>".join(f'· {E(x["role"])}: {E(x["part"])}' for x in s["structure"])
        reading = f'<i>{E(s["reading"])}</i><br>' if lang != "en" else ""
        out.append(
            f'<h3>{i}. {E(s["text"])}</h3>\n<p>{reading}→ {E(s["ko"])}</p>\n'
            f'<table border="1" cellpadding="5" style="border-collapse:collapse">{rows}</table>\n'
            f'<p><b>구조</b><br>{structure}</p>\n'
            f'<p><b>문법</b> {E(s["grammar"]["point"])}<br>{E(s["grammar"]["note"])}</p>')
    out.append("<hr><h2>정답 및 해설</h2>")
    for i, q in enumerate(d["questions"], 1):
        if q["type"] == "문장 삽입":  # 보기가 위치 번호뿐이므로 해석 대신 삽입 문장을 보여 준다
            ko = f'삽입 문장: {E(q["insert"]["ko"])}'
        else:
            ko = "<br>".join(f"{CIRCLED[k]} {E(c)}" for k, c in enumerate(q["choices_ko"]))
        out.append(f'<p><b>Q{i}. 정답 {CIRCLED[q["answer"] - 1]}</b><br>{E(q["stem_ko"])}<br>{ko}'
                   f'<br><b>해설</b> {E(q["explanation"])}</p>')
    return "\n".join(out)


def render(plan, docs):
    # 받은편지함 미리보기에 제목이 보이게 한다. 보관함이 없을 때 중복 확인에도 쓰인다.
    today = " / ".join(f'{plan[k]["topic"]}「{E(docs[k]["title"])}」' for k in docs)
    intro = (f'<p>{plan["date"]} ({plan["weekday"]}) · {today}</p>\n'
             "<p>먼저 스스로 풀어 보세요. 발음·해석·분석·정답은 이어지는 해설 메일 3통에 있습니다.</p>")
    pages = {"1-problems": intro + "\n<hr>\n" + "\n<hr>\n".join(problem(k, docs[k]) for k in docs)}
    for n, k in enumerate(docs, 2):
        pages[f"{n}-{k}"] = analysis(k, docs[k])
    return {name: WRAP % body for name, body in pages.items()}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    day = dt.date.fromisoformat(sys.argv[1])
    folder = ROOT / "out" / str(day)
    plan, docs, errors, warnings = make_plan(day), {}, [], []
    for lang in ("zh", "en", "ja"):
        try:
            docs[lang] = json.loads((folder / f"{lang}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            errors.append(f"{lang}.json을 읽을 수 없음: {e}")
            continue
        e, w = check(lang, docs[lang], plan[lang], load_history(lang, day))
        errors += e
        warnings += w
    if py is None:
        warnings.append("pypinyin이 없어 병음 자동 대조를 건너뜀 (pip install -r requirements.txt)")
    for w in warnings:
        print("WARN ", w)
    for e in errors:
        print("ERROR", e)
    if errors:
        sys.exit(1)
    for name, page in render(plan, docs).items():
        path = folder / f"mail-{name}.html"
        path.write_text(page, encoding="utf-8")
        print(f"OK    {path.relative_to(ROOT).as_posix()} ({len(page):,}자)")


if __name__ == "__main__":
    main()
