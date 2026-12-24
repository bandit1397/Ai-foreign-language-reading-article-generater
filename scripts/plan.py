"""회차별 출제 계획을 만든다. 날짜만으로 계산하므로 다시 실행해도 결과가 같다.

사용: python scripts/plan.py [YYYY-MM-DD] [--force]
발송일이 아니면 {"send": false}만 출력한다. --force는 발송일이 아니어도 계획을 만든다(시험용).
"""
import datetime as dt
import json
import random
import sys
from pathlib import Path

import syllabus as S

ROOT = Path(__file__).resolve().parent.parent
ARCHIVE = ROOT / "archive"
START = dt.date(2026, 12, 24)
EVERY = 3
KST = dt.timezone(dt.timedelta(hours=9))

# 메일 한 통 = 파일 하나. 순서는 영어 → 일본어 → 중국어.
MAILS = {
    "en": "영어 TOEIC (Part 5·6·7)",
    "ja1": "일본어 N2 문자·어휘 + 문법",
    "ja2": "일본어 N2 독해 1 (단문·중문)",
    "ja3": "일본어 N2 독해 2 (통합·주장·정보검색)",
    "zh": "중국어 HSK 4급 (읽기·쓰기)",
}

# 듣기는 메일로 따로 보내지 않고 언어별 PDF에 독해와 함께 싣는다.
LISTENING = {"enl": "영어 TOEIC 듣기", "jal": "일본어 N2 듣기(聴解)", "zhl": "중국어 HSK 4급 듣기(听力)"}
NAMES = {**MAILS, **LISTENING}


def set_number(day):
    return (day - START).days // EVERY


def is_send_day(day):
    return day >= START and (day - START).days % EVERY == 0


def take(items, count, n, offset=0):
    """목록을 회차마다 count개씩 이어서 잘라 쓴다. 한 바퀴 돌기 전에는 반복되지 않는다."""
    return [items[(n * count + offset + i) % len(items)] for i in range(count)]


def topics(lang, count, n, offset=0):
    order = S.TOPICS[:]
    random.Random(f"topics-{lang}").shuffle(order)
    return take(order, count, n, offset)


def answers(rng, count, size=4):
    out = []
    while len(out) < count:
        out += rng.sample(range(1, size + 1), size)
    return out[:count]


class Paper:
    def __init__(self, mail, first=1):
        self.mail, self.units, self.no = mail, [], first

    def unit(self, part, kind, topic, questions, **extra):
        qs = []
        for q in questions:
            qs.append({"no": self.no, **q})
            self.no += 1
        self.units.append({"id": f"{self.mail}-{len(self.units) + 1}", "part": part, "kind": kind,
                           "topic": topic, **extra, "questions": qs})


def plan_en(n, rng):
    p = Paper("en")
    g = take(S.EN_GRAMMAR, 7, n)
    # 문법 4개를 Part 5에, 3개를 Part 6에 쓴다. 어휘 품사도 회차마다 바뀐다.
    pos = take(["명사", "동사", "형용사", "부사", "전치사 관용구"], 2, n)
    ans = answers(rng, 15)
    foci = [f"문법 / {x}" for x in g[:4]] + [f"어휘 / {pos[0]}"]
    for i, (t, f) in enumerate(zip(topics("en", 5, n), foci)):
        p.unit("Part 5 단문 빈칸", "blank", t, [{"focus": f, "answer": ans[i]}])
    foci = [f"문법 / {x}" for x in g[4:]] + [f"어휘 / {pos[1]}", "알맞은 문장 고르기(보기 4개가 모두 문장)"]
    rng.shuffle(foci)
    # 긴 지문은 창 3개(0~2)를 나눠 써서 같은 회차에 분야가 겹치지 않는다.
    long = topics("en", 3, n, offset=9 + n // 6)
    p.unit("Part 6 장문 빈칸", "passage_blank", long[0],
           [{"focus": f, "answer": a} for f, a in zip(foci, ans[5:10])], form=S.EN_FORMS["p6"][n % 5], length="110~150단어")
    kinds = take(S.EN_READING, 4, n)
    single, double = S.EN_FORMS["p7"][n % 7]
    p.unit("Part 7 단일 지문", "reading", long[1], [{"focus": f, "answer": a} for f, a in zip(kinds[:2], ans[10:12])],
           form=single, length="130~180단어")
    p.unit("Part 7 이중 지문", "reading", long[2],
           [{"focus": f, "answer": a} for f, a in zip(kinds[2:] + ["두 지문 연계"], ans[12:])], form=double, length="두 글 합계 220~280단어")
    return [p]


KANA_ROWS = ["あ행", "か행", "さ행", "た행", "な행·は행", "ま행·や행", "ら행·わ행"]


def plan_ja(n, rng):
    ans = answers(rng, 70)
    p = Paper("ja1")
    vocab = [
        ("問題1 漢字読み", "reading_choice", ["음독 명사", "훈독 동사", "음독 する동사", "い형용사·な형용사", "훈독 명사"]),
        ("問題2 表記", "writing_choice", ["음독 명사", "훈독 동사", "음독 する동사", "い형용사·な형용사", "동음이의 한자어"]),
        ("問題3 語形成", "blank", ["접두어(再·未·非·副·諸 등)", "접미어(～性·～率·～化·～向け 등)", "복합동사(～込む·～切る·～直す 등)", "접미어(～状·～費·～賃·～界 등)", "복합명사"]),
        ("問題4 文脈規定", "blank", ["명사", "동사", "부사·의태어", "형용사", "가타카나어"]),
        ("問題5 言い換え類義", "underline", ["부사", "동사", "형용사", "명사", "관용 표현"]),
        ("問題6 用法", "usage", ["한자 명사", "する동사", "훈독 동사", "な형용사·부사", "가타카나어·관용어"]),
    ]
    k = 0
    for i, (part, kind, classes) in enumerate(vocab):
        for j, t in enumerate(topics("ja", 5, n, offset=5 * i)):
            p.unit(part, kind, t, [{"focus": f"어휘 / {classes[j]}", "answer": ans[k],
                                    "hint": f"가능하면 읽기가 {KANA_ROWS[(n + i + 2 * j) % 7]}으로 시작하는 단어"}])
            k += 1
    g = take(S.JA_GRAMMAR, 13, n)
    for j, t in enumerate(topics("ja", 5, n, offset=30)):
        p.unit("問題7 文法形式の判断", "blank", t, [{"focus": f"문법 / {g[j]}", "answer": ans[k]}])
        k += 1
    for j, t in enumerate(topics("ja", 5, n, offset=35)):
        p.unit("問題8 文の組み立て", "scramble", t, [{"focus": f"문법 / {g[5 + j]}", "answer": ans[k], "star": (3, 2, 3, 4, 3)[(n + j) % 5]}])
        k += 1
    # 긴 지문 전체가 창 10칸을 2칸씩 나눠 쓴다. 같은 회차에는 분야가 겹치지 않고 각 유형이 9회에 18개 분야를 돈다.
    def long(slot):
        return topics("ja", 2, n, offset=2 * slot)
    foci = [f"문법 / {x}" for x in g[10:13]] + ["접속 표현", "문말 표현·지시어"]
    rng.shuffle(foci)
    p.unit("問題9 文章の文法", "passage_blank", long(0)[n // 9 % 2],
           [{"focus": f, "answer": a} for f, a in zip(foci, ans[k:k + 5])], form=S.JA_FORMS[n % 5], length="450~600자")
    k += 5

    p2 = Paper("ja2", p.no)
    for j, t in enumerate(topics("ja", 5, n, offset=9)):
        p2.unit("問題10 内容理解(短文)", "reading", t, [{"focus": S.JA_READING["短文"][j], "answer": ans[k]}],
                form=(S.JA_FORMS + ["お知らせ・メール"])[(n + j) % 6], length="180~220자")
        k += 1

    def pair(paper, part, name, slot, forms, length):
        nonlocal k
        kinds = take(S.JA_READING[name], 5, n)
        for j, count in enumerate((3, 2)):
            fs = kinds[:3] if j == 0 else kinds[3:]
            paper.unit(part, "reading", long(slot)[j], [{"focus": f, "answer": a} for f, a in zip(fs, ans[k:k + count])],
                       form=forms[(n + j) % len(forms)], length=length)
            k += count
    pair(p2, "問題11 内容理解(中文)", "中文", 1, S.JA_FORMS, "450~550자")
    p3 = Paper("ja3", p2.no)
    pair(p3, "問題12 統合理解", "統合理解", 2, ["AとBの意見文", "AとBの新聞投書", "相談への二つの回答"], "A와 B 각각 250~300자")
    pair(p3, "問題13 主張理解(長文)", "主張理解", 3, ["論説文", "評論", "随筆"], "750~900자")
    pair(p3, "問題14 情報検索", "情報検索", 4, S.JA_INFO, "안내문 350~500자, 항목별로 한 줄씩")
    return [p, p2, p3]


INITIALS = ["b·p·m·f", "d·t·n·l", "g·k·h", "j·q·x", "zh·ch·sh·r", "z·c·s·y·w"]


def plan_zh(n, rng):
    p = Paper("zh")
    g = take(S.ZH_GRAMMAR, 10, n)
    order = rng.sample(range(1, 6), 5)
    pos = ["명사", "동사", "형용사", "부사", "접속사·전치사·양사"]
    for j, t in enumerate(topics("zh", 5, n)):
        p.unit("읽기 제1부분 단어 채우기", "bank", t, [{
            "focus": f"어휘 / {pos[j]}", "answer": order[j], "sentence_grammar": g[j],
            "style": "A·B 대화" if j >= 3 else "한 문장",
            "hint": f"가능하면 {INITIALS[(n + j) % 6]}로 시작하는 단어"}])
    long = topics("zh", 6, n, offset=5 + n // 3)  # 읽기 2부분 4편 + 3부분 2편
    kinds, ans = take(S.ZH_READING, 5, n), answers(rng, 5)
    for j in range(3):
        p.unit("읽기 제2부분 지문 이해", "reading", long[j], [{"focus": kinds[j], "answer": ans[j]}],
               form=S.ZH_FORMS[(n + j) % 5], length="60~90자")
    p.unit("읽기 제2부분 지문 이해", "reading", long[3], [{"focus": f, "answer": a} for f, a in zip(kinds[3:], ans[3:])],
           form=S.ZH_FORMS[(n + 3) % 5], length="100~140자")
    for j, count in enumerate((3, 2)):
        p.unit("읽기 제3부분 절 채우기", "clause_blank", long[4 + j],
               [{"focus": "문맥에 맞는 절", "answer": a} for a in rng.sample((1, 2, 3), 3)[:count]],
               form=S.ZH_FORMS[(n + j + 1) % 5], length="130~180자")
    for j, t in enumerate(topics("zh", 5, n, offset=11)):
        p.unit("쓰기 제1부분 단어로 문장 쓰기", "make_sentence", t, [{"focus": f"문법 / {g[5 + j]}",
               "hint": f"제시어는 {pos[(n + j) % 4]}"}])
    p.unit("쓰기 제2부분 짧은 글쓰기", "essay", topics("zh", 1, n, offset=16)[0], [{"focus": "80자 이상 글쓰기"}],
           form=["경험 이야기", "의견", "소개", "편지"][n % 4])
    return [p]


# 듣기 형식: show는 문제지에 인쇄할 것, ask는 질문을 들려줄 때(before·after), say는 보기를 읽어 주는지.
def listen(p, part, style, topic, questions, **extra):
    p.unit(part, "listen", topic, questions, style=style, **extra)


def plan_enl(n, rng):
    p = Paper("enl")
    ans = answers(rng, 5) + answers(rng, 5, 3) + answers(rng, 10)
    for j, t in enumerate(topics("enl", 5, n)):
        listen(p, "Part 1 사진 묘사", "photo", t, [{"focus": S.LISTEN["en_photo"][j], "answer": ans[j]}], choices=4)
    kinds = take(S.LISTEN["en_response"], 5, n)
    for j, t in enumerate(topics("enl", 5, n, offset=5)):
        listen(p, "Part 2 질의응답", "response", t, [{"focus": kinds[j], "answer": ans[5 + j]}], choices=3)
    k = 10
    for part, forms, off in (("Part 3 짧은 대화", "en_dialog", 10), ("Part 4 짧은 담화", "en_talk", 13)):
        fs = take(S.LISTEN["en_talk"], 5, n, offset=off)
        for j, count in enumerate((3, 2)):
            pairs = zip((fs[:3], fs[3:])[j], ans[k:k + count])
            listen(p, part, "talk", topics("enl", 2, n, offset=off)[j], [{"focus": f, "answer": a} for f, a in pairs],
                   form=take(S.LISTEN_FORMS[forms], 2, n)[j], length=("90~130단어", "60~100단어")[j],
                   choices=4, show=["stem", "choices"], ask=["after"])
            k += count
    return p


def plan_jal(n, rng):
    p, ans = Paper("jal"), answers(rng, 15)
    for i, (part, name, forms, length, extra) in enumerate((
            ("問題1 課題理解", "ja_task", "ja_dialog", "200~320자", {"show": ["choices"], "ask": ["before", "after"]}),
            ("問題2 ポイント理解", "ja_point", "ja_dialog", "200~320자", {"show": ["choices"], "ask": ["before", "after"]}),
            ("問題3 概要理解", "ja_gist", "ja_talk", "180~300자", {"ask": ["after"], "say": True}))):
        for j, t in enumerate(topics("jal", 5, n, offset=5 * i)):
            listen(p, part, "talk", t, [{"focus": S.LISTEN[name][j], "answer": ans[5 * i + j]}],
                   form=S.LISTEN_FORMS[forms][(n + i + j) % 5], length=length, choices=4, **extra)
    kinds, ans = take(S.LISTEN["ja_response"], 5, n), answers(rng, 5, 3)
    for j, t in enumerate(topics("jal", 5, n, offset=15)):
        listen(p, "問題4 即時応答", "response", t, [{"focus": kinds[j], "answer": ans[j]}], choices=3)
    kinds, ans = S.LISTEN["ja_mix"], answers(rng, 5)
    for j, t in enumerate(topics("jal", 4, n, offset=2)):
        last = j == 3
        listen(p, "問題5 統合理解", "talk", t, [{"focus": f, "answer": a} for f, a in (zip(kinds[3:], ans[3:]) if last else [(kinds[j], ans[j])])],
               form="네 가지를 소개하는 설명 뒤에 두 사람의 대화" if last else "세 사람의 대화", length="300~450자",
               choices=4, ask=["after"], **({"show": ["choices"]} if last else {"say": True}))
    return p


def plan_zhl(n, rng):
    p, ans = Paper("zhl"), answers(rng, 15)
    for i, (part, length) in enumerate((("듣기 짧은 대화", "20~60자"), ("듣기 긴 대화", "50~100자"))):
        kinds = take(S.LISTEN["zh_talk"], 5, n, offset=3 * i)
        for j, t in enumerate(topics("zhl", 5, n, offset=5 * i)):
            listen(p, part, "talk", t, [{"focus": kinds[j], "answer": ans[5 * i + j]}], form=S.LISTEN_FORMS["zh_dialog"][(n + i + j) % 5],
                   length=length, turns=("2번", "4~5번")[i], choices=4, show=["choices"], ask=["after"])
    kinds, k = take(S.LISTEN["zh_passage"], 5, n), 0
    for j, count in enumerate((2, 2, 1)):
        listen(p, "듣기 단문 이해", "talk", topics("zhl", 3, n, offset=10)[j],
               [{"focus": f, "answer": a} for f, a in zip(kinds[k:k + count], ans[10 + k:])], form=S.ZH_FORMS[(n + j) % 5],
               length="80~130자" if count == 2 else "50~90자", choices=4, show=["choices"], ask=["after"])
        k += count
    return p


def make_plan(day):
    n = set_number(day)
    papers = [x for lang, f in (("en", plan_en), ("ja", plan_ja), ("zh", plan_zh))
              for x in f(n, random.Random(f"{lang}-{n}"))]
    heard = [f(n, random.Random(f"{f.__name__}-{n}")) for f in (plan_enl, plan_jal, plan_zhl)]
    return {"date": day.isoformat(), "set": n + 1, "mails": {p.mail: p.units for p in papers},
            "listening": {p.mail: p.units for p in heard}}


def load_history(mail, before, limit=40):
    files = sorted(ARCHIVE.glob(f"????-??-??/{mail}.json"), reverse=True)
    return [(f.parent.name, json.loads(f.read_text(encoding="utf-8")))
            for f in files if f.parent.name < str(before)][:limit]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    args = [a for a in sys.argv[1:] if a != "--force"]
    day = dt.date.fromisoformat(args[0]) if args else dt.datetime.now(KST).date()
    if not is_send_day(day) and "--force" not in sys.argv:
        print(json.dumps({"date": day.isoformat(), "send": False}))
        return
    plan = {"send": True, **make_plan(day)}
    plan["avoid"] = {m: sorted({q["tested"] for _, d in load_history(m, day) for u in d["units"]
                                for q in u["questions"] if q.get("tested")}) for m in NAMES}
    # 한 유닛을 한 줄로 출력해 읽기 쉽게 한다.
    print(f'date={plan["date"]} set={plan["set"]} send=true')
    for mail, units in {**plan["mails"], **plan["listening"]}.items():
        print(f"\n## {mail}.json  {NAMES[mail]}")
        for u in units:
            print(json.dumps(u, ensure_ascii=False))
        if plan["avoid"][mail]:
            print("avoid:", ", ".join(plan["avoid"][mail]))


if __name__ == "__main__":
    main()
