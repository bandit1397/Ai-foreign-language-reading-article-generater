"""문제 파일(out/날짜/{en,ja1,ja2,ja3,zh}.json)을 검사하고 이메일 HTML을 만든다.

듣기(enl, jal, zhl)는 listen-*.html과 음성 대본(*.audio.json)을 만든다. 메일로 보내지 않고 PDF에 싣는다.

사용: python scripts/build.py YYYY-MM-DD [en ja1 enl ...]   (이름을 주면 그 파일만)
ERROR가 있는 파일은 메일을 만들지 않고 종료 코드 1로 끝난다.
"""
import datetime as dt
import difflib
import html
import json
import re
import sys
from pathlib import Path

import audio
from plan import LISTENING, MAILS, NAMES, ROOT, load_history, make_plan

try:
    from pypinyin import Style, pinyin as py
except ImportError:
    py = None

CIRCLED = "①②③④⑤"
HANZI = "\u3400-\u9fff"
PUNCT = re.compile(r"[\W_]+")
TONES = str.maketrans("āáǎàēéěèīíǐìōóǒòūúǔùǖǘǚǜ", "aaaaeeeeiiiioooouuuuüüüü")
SINGLE = {"blank", "reading_choice", "writing_choice", "underline", "usage", "scramble", "bank", "make_sentence"}
WITH_READINGS = {"blank", "passage_blank", "underline", "usage", "reading", "listen"}  # 해설의 보기에 발음을 붙이는 형식
MIN_WORDS = {"en": 40, "ja1": 60, "ja2": 40, "ja3": 50, "zh": 50, "enl": 30, "jal": 40, "zhl": 30}
SPEAKER = {"W": "여", "M": "남", "W2": "여2", "M2": "남2", "N": "진행"}
LETTERS = str.maketrans({c: f"({x})" for c, x in zip(CIRCLED, "ABCD")})  # 토익 듣기는 (A)~(D)로 읽는다
GMAIL_LIMIT = 100_000  # 약 102KB를 넘으면 Gmail이 뒷부분을 접는다


# ── 발음 검사 ────────────────────────────────────────────────
def readings(ch, toneless):
    found = set(py(ch, style=Style.TONE, heteronym=True)[0])
    found |= {"一": {"yí", "yì"}, "不": {"bú"}, "儿": {"r"}, "谁": {"shéi", "shuí"}}.get(ch, set())
    found |= {r.translate(TONES) for r in found}  # 경성
    if toneless:
        found = {r.translate(TONES) for r in found}
    return "(?:" + "|".join(sorted(map(re.escape, found), key=len, reverse=True)) + ")"


def pinyin_matches(text, reading, toneless=False):
    parts = [readings(ch, toneless) if re.match(f"[{HANZI}]", ch) else ".*?" for ch in PUNCT.sub("", text)]
    target = PUNCT.sub("", reading).lower()
    if toneless:
        target = target.translate(TONES)
    return re.fullmatch("".join(parts), target) is not None


def hiragana(s):
    return "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in s)


def kana_matches(text, reading):
    """원문의 가나는 읽기에 그대로 있어야 하고, 한자·숫자·영문 자리에는 1자 이상이 온다."""
    pattern = ""
    for run in re.findall(r"[ぁ-ゖー]+|[^ぁ-ゖー]+", hiragana(PUNCT.sub("", text))):
        pattern += re.escape(run) if re.match("[ぁ-ゖー]", run) else ".+"
    return re.fullmatch(pattern, hiragana(PUNCT.sub("", reading))) is not None


def check_reading(lang, at, text, reading, errors, warnings):
    if lang == "zh" and py is not None and not pinyin_matches(text, reading):
        if pinyin_matches(text, reading, toneless=True):
            warnings.append(f"{at}: 성조 확인 필요 - {text} / {reading}")
        else:
            errors.append(f"{at}: 병음이 원문과 맞지 않음 - {text} / {reading}")
    if lang == "ja":
        if re.search(f"[{HANZI}ァ-ヶ]", reading):
            errors.append(f"{at}: 읽기는 히라가나만 사용 - {reading}")
        elif not kana_matches(text, reading):
            errors.append(f"{at}: 읽기가 원문과 맞지 않음 - {text} / {reading}")


# ── 문제 검사 ────────────────────────────────────────────────
def same(a, b):
    return PUNCT.sub("", str(a)).lower() == PUNCT.sub("", str(b)).lower()


def bank_words(units):
    return {q["answer"]: q.get("blank", "") for u in units if u["kind"] == "bank" for q in u["questions"]}


def merge(plan_units, units):
    """계획의 분야·정답 번호 등을 작성된 문제에 합친다. 작성자는 이 값들을 다시 적지 않는다."""
    errors, out = [], []
    given = {u.get("id"): u for u in units}
    for p in plan_units:
        u = given.get(p["id"])
        if u is None or len(u.get("questions", [])) != len(p["questions"]):
            errors.append(f"{p['id']}: 문제 {len(p['questions'])}개가 필요함")
            continue
        out.append({**u, **p, "questions": [{**q, **pq} for q, pq in zip(u["questions"], p["questions"])]})
    extra = set(given) - {p["id"] for p in plan_units}
    if extra:
        errors.append(f"계획에 없는 유닛: {sorted(map(str, extra))}")
    return out, errors


def check_notes(lang, u, q, errors, warnings):
    """일본어·중국어 해설에 싣는 질문과 보기의 발음(stem_r, choices_r, options_r)을 검사한다."""
    at, kind = f"{u['id']} 문제 {q['no']}", u["kind"]
    pairs = [("stem_r", [q.get("stem", "")], [q.get("stem_r", "")])] if kind in ("reading", "essay", "listen") else []
    if kind in WITH_READINGS and q.get("focus") != "문장 삽입":
        pairs.append(("choices_r", q.get("choices", []), q.get("choices_r", [])))
    if kind == "clause_blank":
        pairs.append(("options_r", u.get("options", []), u.get("options_r", [])))
    for key, texts, rs in pairs:
        need = [bool(re.search(f"[{HANZI}]", t)) for t in texts]
        if any(need) and len(rs) != len(texts):
            errors.append(f"{at}: {key}에 발음 {len(texts)}개가 필요함")
            continue
        for t, r in ((t, r) for t, r, n in zip(texts, rs, need) if n):
            if r:
                check_reading(lang, f"{at} {key}", t, r, errors, warnings)
            else:
                errors.append(f"{at}: {key}에 '{t}'의 발음이 없음")


def check_question(lang, u, q, errors):
    at, kind, sents = f"{u['id']} 문제 {q['no']}", u["kind"], u["sents"]
    err = lambda m: errors.append(f"{at}: {m}")
    for key in ("tested", "why"):
        if not q.get(key):
            err(f"{key} 없음")
    n = q.get("s", 1)
    text = sents[n - 1]["t"] if isinstance(n, int) and 1 <= n <= len(sents) else ""
    ch = u.get("options", []) if kind == "clause_blank" else q.get("choices", [])
    size = 3 if kind == "clause_blank" else u.get("choices", 4)
    right = None
    if kind not in ("bank", "make_sentence", "essay"):
        if len(ch) != size or len(set(ch)) != size:
            err(f"보기는 서로 다른 {size}개여야 함")
            return
        right = ch[q["answer"] - 1]
        ko = u.get("options_ko", []) if kind == "clause_blank" else q.get("choices_ko", [])
        if kind not in ("reading_choice", "scramble") and len(ko) != size:
            err(f"보기 해석이 {size}개여야 함")
    if kind in ("blank", "passage_blank", "bank", "clause_blank"):
        b = q.get("blank") or ""
        if not b or text.count(b) != 1:
            err(f"blank '{b}'가 {n}번 문장에 정확히 한 번 나와야 함")
        elif right is not None and not same(b, right):
            err(f"정답 보기 '{right}'와 blank '{b}'가 다름 (정답은 {q['answer']}번이어야 함)")
    if kind in ("reading_choice", "writing_choice", "underline"):
        m = q.get("mark") or ""
        if not m or text.count(m) != 1:
            err(f"mark '{m}'가 문장에 정확히 한 번 나와야 함")
        elif kind == "reading_choice" and (any(re.search("[^ぁ-ゖー]", c) for c in ch) or not kana_matches(m, right)
                                         or right not in sents[n - 1].get("r", "")):
            err("보기는 히라가나여야 하고 정답은 문장 읽기(r)에 나온 mark의 읽기여야 함")
        elif kind == "writing_choice" and (right != m or not q.get("kana") or not kana_matches(m, q["kana"])):
            err("정답 보기는 mark와 같아야 하고 kana는 그 읽기여야 함")
    if kind == "usage" and not (q.get("word") and same(right, text)):
        err("word가 있어야 하고 sents[0].t는 정답 보기와 같아야 함")
    if kind == "scramble":
        o = q.get("order", [])
        if sorted(o) != [1, 2, 3, 4]:
            err("order는 1~4의 순열이어야 함")
        elif text.count("".join(ch[i - 1] for i in o)) != 1:
            err("order대로 이은 보기가 문장에 한 번 나와야 함")
        elif o[q["star"] - 1] != q["answer"]:
            err(f"★({q['star']}번째 칸)에 올 보기는 {q['answer']}번이어야 함")
        elif o == [1, 2, 3, 4]:
            err("보기가 이미 정답 순서임")
    if kind == "listen":
        if u["style"] == "talk" and not (q.get("stem") and q.get("stem_ko")):
            err("stem, stem_ko 필요")
        if u["style"] == "photo" and not (u.get("scene") and same(right, text)):
            err("scene이 있어야 하고 sents[0].t는 정답 보기와 같아야 함")
    if kind == "reading":
        if not q.get("stem") or not q.get("stem_ko"):
            err("stem, stem_ko 필요")
        m = q.get("mark")
        if m and text.count(m) != 1:
            err(f"mark '{m}'가 {n}번 문장에 정확히 한 번 나와야 함")
        if q["focus"].startswith("下線部") and not m:
            err("밑줄 문제에는 mark가 필요함")
        if q["focus"] == "문장 삽입":
            i = q.get("insert") or {}
            a = i.get("after", [])
            if not i.get("text") or not i.get("ko") or len(a) != 4 or a != sorted(set(a)) \
                    or not all(isinstance(x, int) and 1 <= x <= len(sents) for x in a):
                err("insert에는 text, ko, 오름차순 문장 번호 4개(after)가 필요함")
    if kind == "make_sentence" and (not q.get("scene") or not q.get("word") or q["word"] not in "".join(s["t"] for s in sents)):
        err("scene, word가 필요하고 모범 답안에 word가 들어가야 함")
    if kind == "essay":
        if not q.get("stem") or not q.get("stem_ko"):
            err("stem, stem_ko 필요")
        if len(re.findall(f"[{HANZI}]", "".join(s["t"] for s in sents))) < 80:
            err("모범 답안이 80자 미만")


def check_length(lang, u, warnings):
    """지문 길이를 잰다. A·B 글은 따로 재서 머리말(h)이 엉뚱한 문장에 붙은 경우를 잡는다."""
    span = re.search(r"(\d+)~(\d+)", u.get("length", ""))
    if not span:
        return []
    lo, hi = int(span[1]), int(span[2])
    parts = []
    for s in u["sents"]:
        if s.get("h") or not parts:
            parts.append(0)
        parts[-1] += len(s["t"].split()) if lang == "en" else len(s["t"])
    if "각각" in u["length"]:
        if len(parts) != 2 or not all(lo * 0.8 <= x <= hi * 1.2 for x in parts):
            return [f"{u['id']}: A와 B는 각각 {lo}~{hi}자여야 함 (현재 {parts}). 머리말 h의 위치도 확인"]
    elif not lo * 0.85 <= sum(parts) <= hi * 1.2:
        warnings.append(f"{u['id']}: 지문 길이 {sum(parts)} (기준 {u['length']})")
    return []


def check_listening(lang, u, errors, warnings):
    """말하는 사람 표시와 상황 설명을 검사한다. 표시가 없으면 음성을 만들 수 없다."""
    voices = [s.get("v") for s in u["sents"]]
    if any(v not in SPEAKER for v in voices):
        errors.append(f"{u['id']}: 모든 문장에 v(W, M, W2, M2, N)가 필요함")
    if u["style"] != "talk" and len(u["sents"]) != 1:
        errors.append(f"{u['id']}: sents는 한 문장이어야 함")
    if any(x in u.get("form", "") + u["part"] for x in ("대화", "会話")) and len(set(voices)) < (3 if "3인" in u["form"] or "세 사람" in u["form"] else 2):
        errors.append(f"{u['id']}: {u['form']}에 맞게 서로 다른 v가 필요함")
    if any(re.match(r"\s*(男|女|M|W|A|B)\d?\s*[：:]", s["t"]) for s in u["sents"]):
        errors.append(f"{u['id']}: 말하는 사람은 t가 아니라 v에 적어야 함")
    if lang == "ja" and u["style"] == "talk":
        i = u.get("intro") or {}
        if not all(i.get(k) for k in ("t", "r", "ko")):
            errors.append(f"{u['id']}: intro(상황 설명)에 t, r, ko가 필요함")
        else:
            check_reading(lang, f"{u['id']} intro", i["t"], i["r"], errors, warnings)


def check(mail, doc, plan_units, history=()):
    lang, warnings = mail[:2], []
    units, errors = merge(plan_units, doc.get("units", []))
    old = [(d, s["t"]) for d, x in history for u in x["units"] for s in u["sents"]]
    for u in units:
        sents = u.get("sents", [])
        if not sents or (u["kind"] in SINGLE and len(sents) > 2):
            errors.append(f"{u['id']}: sents가 필요함 (한 문장 문제는 2개 이하)")
            continue
        bad = [i for i, s in enumerate(sents, 1)
               if not all(s.get(k) for k in (("t", "ko", "a") if lang == "en" else ("t", "r", "ko", "a")))]
        if bad:
            errors.append(f"{u['id']}: {bad}번 문장에 빠진 항목이 있음 (t, r, ko, a)")
            continue
        for i, s in enumerate(sents, 1):
            check_reading(lang, f"{u['id']} {i}번 문장", s["t"], s.get("r", ""), errors, warnings)
            for d, t in old:
                if len(t) > 15 and difflib.SequenceMatcher(None, s["t"], t).quick_ratio() > 0.85 \
                        and difflib.SequenceMatcher(None, s["t"], t).ratio() > 0.85:
                    errors.append(f"{u['id']} {i}번 문장: {d}에 거의 같은 문장이 있음")
                    break
        if u["kind"] == "listen":
            check_listening(lang, u, errors, warnings)
        for q in u["questions"]:
            check_question(lang, u, q, errors)
            if lang != "en":
                check_notes(lang, u, q, errors, warnings)
        errors += check_length(lang, u, warnings)
        for i, x in enumerate(sents, 1):
            if "__" in x["a"] or "＿" in x["a"]:
                errors.append(f"{u['id']} {i}번 문장: 분석에는 빈칸 대신 완성된 표현을 적어야 함")
    bank = bank_words(units)
    if bank and len(set(bank.values())) != 5:
        errors.append("단어 채우기의 정답 단어 5개가 서로 달라야 함")
    words = doc.get("words", [])
    if len(words) < MIN_WORDS[mail]:
        errors.append(f"단어 정리가 {len(words)}개 (최소 {MIN_WORDS[mail]}개)")
    for w in words:
        if not w.get("w") or not w.get("ko") or (lang != "en" and not w.get("r")):
            errors.append(f"단어 항목이 불완전함 - {w}")
        elif lang != "en":
            check_reading(lang, "단어", w["w"], w["r"], errors, warnings)
    tested = [q.get("tested") for u in units for q in u["questions"] if u["kind"] not in ("reading", "essay", "clause_blank", "listen")]
    for t in {t for t in tested if t and tested.count(t) > 1}:
        errors.append(f"같은 출제어가 두 번 나옴 - {t}")
    return units, errors, warnings


# ── 이메일 HTML ──────────────────────────────────────────────
E = html.escape


def choice_line(choices):
    sep = "<br>" if max(map(len, choices)) > 14 else "　"
    return sep.join(f"{CIRCLED[i]} {E(c)}" for i, c in enumerate(choices))


def passage(u, lang):
    """지문을 문제지 모양으로 만든다. 빈칸·밑줄·삽입 위치를 표시하고 해석은 싣지 않는다."""
    texts = [E(s["t"]) for s in u["sents"]]
    for q in u["questions"]:
        i = q.get("s", 1) - 1
        if u["kind"] in ("passage_blank", "clause_blank"):
            texts[i] = texts[i].replace(E(q["blank"]), f"［ <b>{q['no']}</b> ］", 1)
        elif q.get("mark"):
            texts[i] = texts[i].replace(E(q["mark"]), f"<u>{E(q['mark'])}</u>", 1)
        if q.get("insert") and q["focus"] == "문장 삽입":
            for k, a in enumerate(q["insert"]["after"]):
                texts[a - 1] += f" <b>[{CIRCLED[k]}]</b>"
    out = ""
    for i, (s, t) in enumerate(zip(u["sents"], texts)):
        if s.get("h"):
            out += f"{'</p>' if out else ''}<p><b>▪ {E(s['h'])}</b><br>"
        elif s.get("p") or not out:
            out += f"{'</p>' if out else ''}<p>"
        elif lang == "en":
            out += " "
        out += t
    return out + "</p>"


def single(u, q):
    texts = [E(s["t"]) for s in u["sents"]]
    i, kind = q.get("s", 1) - 1, u["kind"]
    if kind in ("blank", "bank"):
        texts[i] = texts[i].replace(E(q["blank"]), "（＿＿＿）", 1)
    elif kind == "writing_choice":
        texts[i] = texts[i].replace(E(q["mark"]), f"<u>{E(q['kana'])}</u>", 1)
    elif kind in ("reading_choice", "underline"):
        texts[i] = texts[i].replace(E(q["mark"]), f"<u>{E(q['mark'])}</u>", 1)
    elif kind == "scramble":
        blanks = " ".join("＿★＿" if k == q["star"] else "＿＿" for k in range(1, 5))
        texts[i] = texts[i].replace(E("".join(q["choices"][k - 1] for k in q["order"])), f" {blanks} ", 1)
    return "<br>".join(texts)


def problems(units, lang):
    out, part = [], None
    for u in units:
        if u["part"] != part:
            part = u["part"]
            out.append(f"<h3>{E(part)}</h3>")
            if u["kind"] == "bank":
                b = bank_words(units)
                out.append("<p>" + "　".join(f"{CIRCLED[k - 1]} {E(b[k])}" for k in sorted(b)) + "</p>")
        kind = u["kind"]
        if kind in ("passage_blank", "clause_blank", "reading"):
            nos = [q["no"] for q in u["questions"]]
            label = f"{nos[0]}~{nos[-1]}" if len(nos) > 1 else str(nos[0])
            out.append(f'<p>[{label}] <small>{E(u.get("title", ""))}</small></p>{passage(u, lang)}')
            if kind == "clause_blank":
                out.append(f"<p>{choice_line(u['options'])}</p>")
        for q in u["questions"]:
            head = f"<b>{q['no']}.</b> "
            if kind == "reading":
                stem = E(q["stem"]) + (f'<br>「{E(q["insert"]["text"])}」' if q["focus"] == "문장 삽입" else "")
                out.append(f"<p>{head}{stem}<br>{choice_line(q['choices'])}</p>")
            elif kind == "passage_blank":
                out.append(f"<p>{head}{choice_line(q['choices'])}</p>")
            elif kind == "usage":
                out.append(f"<p>{head}<b>{E(q['word'])}</b><br>{choice_line(q['choices'])}</p>")
            elif kind == "make_sentence":
                out.append(f"<p>{head}[장면] {E(q['scene'])}<br>제시어: <b>{E(q['word'])}</b></p>")
            elif kind == "essay":
                out.append(f"<p>{head}{E(q['stem'])}</p>")
            elif kind == "bank":
                out.append(f"<p>{head}{single(u, q)}</p>")
            elif kind != "clause_blank":
                out.append(f"<p>{head}{single(u, q)}<br>{choice_line(q['choices'])}</p>")
    return "\n".join(out)


GUIDE = {"photo": "장면 설명을 읽고, 음성으로 나오는 문장 가운데 장면에 맞는 것을 고르세요.",
         "response": "음성으로 나오는 말을 듣고 알맞은 응답을 고르세요.",
         "talk": "음성을 듣고 질문에 답하세요."}


def listening_problems(units):
    """듣기 문제지. 음성으로만 나오는 질문·보기·대본은 싣지 않는다."""
    out, part = [], None
    for u in units:
        if u["part"] != part:
            part = u["part"]
            out.append(f"<h3>{E(part)}</h3><p><small>{GUIDE[u['style']]}</small></p>")
        show, nos = u.get("show", []), [q["no"] for q in u["questions"]]
        if len(nos) > 1:
            out.append(f"<p>[{nos[0]}~{nos[-1]}] <small>같은 내용을 듣고 푸는 문제</small></p>")
        for q in u["questions"]:
            lines = [f"<b>{q['no']}.</b> " + (f"[장면] {E(u['scene'])}" if u["style"] == "photo" else E(q["stem"]) if "stem" in show else "")]
            lines.append(choice_line(q["choices"]) if "choices" in show else "　".join(CIRCLED[:u["choices"]]))
            out.append("<p>" + "<br>".join(lines) + "</p>")
    return "\n".join(out)


def answer_table(units):
    cells = [f"{q['no']} {CIRCLED[q['answer'] - 1]}" if "answer" in q else f"{q['no']} 모범답안"
             for u in units for q in u["questions"]]
    return "<p>" + "<br>".join("　".join(cells[i:i + 5]) for i in range(0, len(cells), 5)) + "</p>"


def choice_notes(choices, readings, meanings):
    """해설의 보기: 원문, 발음(영어는 없음), 뜻. 긴 보기는 줄을 나눈다."""
    long = max(map(len, choices)) > (28 if all(c.isascii() for c in choices) else 10)
    rows = []
    for i, (c, m) in enumerate(zip(choices, meanings)):
        r = readings[i] if i < len(readings) else ""
        sound = f"<i>{E(r)}</i>" if r else ""
        rows.append(f"{CIRCLED[i]} {E(c)}" + (f"<br>{sound}" if long and sound else f" {sound}" if sound else "")
                    + (f"<br>→ {E(m)}" if long else f" {E(m)}"))
    return "<br>".join(rows)


def sentence(label, s):
    """원문, 발음, 해석, 분석을 한 묶음으로 보여 준다."""
    sound = [f"<i>{E(s['r'])}</i>"] if s.get("r") else []
    return [f"{label}{E(s['t'])}", *sound, "→ " + E(s["ko"]), f"<small>[분석] {E(s['a'])}</small>"]


def explanations(units):
    """문장마다 원문, 발음, 해석, 분석을 문제별 해설에 함께 싣는다."""
    out, part = [], None
    for u in units:
        if u["part"] != part:
            part = u["part"]
            out.append(f"<h3>{E(part)}</h3>")
        alone = u["kind"] in SINGLE or u.get("style") in ("photo", "response")
        if not alone:
            nos = [str(q["no"]) for q in u["questions"]]
            out.append(f"<h4>[{'~'.join(dict.fromkeys((nos[0], nos[-1])))}] {E(u.get('title_ko', u['part']))}</h4>")
            if u.get("intro"):
                i = u["intro"]
                out.append(f"<p>{E(i['t'])}<br><i>{E(i.get('r', ''))}</i><br>→ {E(i['ko'])}</p>")
            for i, s in enumerate(u["sents"], 1):
                head = f"<b>▪ {E(s['h'])}</b><br>" if s.get("h") else ""
                out.append(f"<p>{head}" + "<br>".join(sentence(f"({i}) " + (f"{SPEAKER[s['v']]}: " if s.get("v") else ""), s)) + "</p>")
        if u["kind"] == "clause_blank":
            out.append(f"<p>{choice_notes(u['options'], u.get('options_r', []), u['options_ko'])}</p>")
        for q in u["questions"]:
            kind = u["kind"]
            lines = [f"<b>{q['no']}. " + (f"정답 {CIRCLED[q['answer'] - 1]}</b>" if "answer" in q else "모범 답안</b>")]
            if kind == "scramble":
                lines[0] += " (" + "→".join(CIRCLED[k - 1] for k in q["order"]) + ")"
            if q.get("stem"):
                lines.append(E(q["stem"]))
            if q.get("stem_r"):
                lines.append(f"<i>{E(q['stem_r'])}</i>")
            if q.get("stem_ko"):
                lines.append(E(q["stem_ko"]))
            if kind == "reading" and q["focus"] == "문장 삽입":
                lines.append(f"삽입 문장: {E(q['insert']['ko'])}")
            if u.get("scene"):
                lines.append(f"[장면] {E(u['scene'])}")
            if alone:
                for s in u["sents"]:
                    lines += sentence("", s)
            if q.get("choices_ko") and q["focus"] != "문장 삽입":
                lines.append(choice_notes(q["choices"], q.get("choices_r", []), q["choices_ko"])
                             if kind in WITH_READINGS else choice_line(q["choices_ko"]))
            lines.append("<b>해설</b> " + E(q["why"]))
            out.append("<p>" + "<br>".join(lines) + "</p>")
    return "\n".join(out)


def coverage(units):
    parts = {}
    for u in units:
        parts.setdefault(u["part"], []).append(
            f"{u['topic']}({', '.join(q['focus'].split(' / ')[-1] for q in u['questions'])})")
    return "<p>" + "<br>".join(f"<b>{E(k)}</b> {E(' · '.join(v))}" for k, v in parts.items()) + "</p>"


def render(mail, day, number, units, words):
    glossary = "<br>".join(E(f"{w['w']} {w['r']} : {w['ko']}" if w.get("r") and w["r"] != w["w"] else f"{w['w']} : {w['ko']}") for w in words)
    gap = "<br>".join(["　"] * 12)
    count = sum(len(u["questions"]) for u in units)
    sheet = listening_problems(units) if mail in LISTENING else problems(units, mail[:2])
    parts = [("문제", sheet + f"""
<hr>
<p><b>여기부터 정답입니다. 문제를 다 푼 뒤에 내려가세요.</b></p>
<p>{gap}</p>"""), ("정답표", answer_table(units)), ("문제별 해설", explanations(units)),
             ("단어 정리", f"<p>{glossary}</p>"), ("이번 회차 출제표", coverage(units))]
    body = "\n".join(f"<h2>{i}. {name}</h2>\n{text}" for i, (name, text) in enumerate(parts, 1))
    page = f"""<div style="font-size:16px;line-height:1.7;max-width:720px">
<h2>{E(NAMES[mail])}</h2>
<p>제{number}회 · {day} · {count}문제<br><small>문제 → 정답표 → 해설(뜻·문장 분석) → 단어 정리 → 출제표</small></p>
<hr>
{body}
</div>
"""
    return page.translate(LETTERS) if mail == "enl" else page


def page_name(mail):
    return f"listen-{mail}.html" if mail in LISTENING else f"mail-{list(MAILS).index(mail) + 1}-{mail}.html"


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    day = dt.date.fromisoformat(sys.argv[1])
    names = sys.argv[2:] or list(NAMES)
    folder, plan, failed = ROOT / "out" / str(day), make_plan(day), False
    plans = {**plan["mails"], **plan["listening"]}
    if py is None:
        print("WARN  pypinyin이 없어 병음 자동 대조를 건너뜀 (pip install -r requirements.txt)")
    for mail in names:
        try:
            doc = json.loads((folder / f"{mail}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            print(f"ERROR {mail}.json을 읽을 수 없음: {e}")
            failed = True
            continue
        units, errors, warnings = check(mail, doc, plans[mail], load_history(mail, day))
        for w in warnings:
            print("WARN ", w)
        for e in errors:
            print("ERROR", e)
        if errors:
            failed = True
            continue
        page = render(mail, day, plan["set"], units, doc["words"])
        path = folder / page_name(mail)
        path.write_text(page, encoding="utf-8")
        if mail in LISTENING:
            script = audio.script(mail[:2], units)
            (folder / f"{mail}.audio.json").write_text(json.dumps(script, ensure_ascii=False), encoding="utf-8")
        size = len(page.encode())
        print(f"OK    {path.relative_to(ROOT).as_posix()} ({len(page):,}자, {size / 1000:.0f}KB)"
              + (" - Gmail이 뒷부분을 접을 수 있음: 분석과 해설을 더 간결하게" if size > GMAIL_LIMIT and mail in MAILS else ""))
    sys.exit(failed)


if __name__ == "__main__":
    main()
