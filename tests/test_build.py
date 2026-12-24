import copy
import datetime as dt
import sys
import unittest
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import build
import plan
import syllabus

DAY = plan.START


def plans(count):
    return [plan.make_plan(DAY + dt.timedelta(3 * i))["mails"] for i in range(count)]


class PlanTest(unittest.TestCase):
    def test_every_three_days_across_months(self):
        days = [DAY + dt.timedelta(i) for i in range(-5, 400)]
        sent = [d for d in days if plan.is_send_day(d)]
        self.assertEqual([str(d) for d in sent[:4]], ["2026-12-24", "2026-12-27", "2026-12-30", "2027-01-02"])
        self.assertEqual({(b - a).days for a, b in zip(sent, sent[1:])}, {3})

    def test_question_counts(self):
        for p in plans(20):
            parts = Counter(u["part"][:5] if m == "en" else u["part"] for m, us in p.items() for u in us for _ in u["questions"])
            essay = parts.pop("쓰기 제2부분 짧은 글쓰기")
            self.assertEqual(essay, 1)
            total = {m: sum(len(u["questions"]) for u in us) for m, us in p.items()}
            self.assertEqual(total["en"], 15)
            self.assertEqual(total["ja1"] + total["ja2"] + total["ja3"], 70)
            self.assertEqual(total["zh"], 21)
            ja = Counter(u["part"] for m in ("ja1", "ja2", "ja3") for u in p[m] for _ in u["questions"])
            self.assertEqual((len(ja), set(ja.values())), (14, {5}))

    def test_all_topics_in_every_set(self):
        for p in plans(40):
            self.assertEqual({u["topic"] for us in p.values() for u in us}, set(syllabus.TOPICS))

    def test_long_passages_do_not_share_a_topic(self):
        for p in plans(40):
            for mails in (("en",), ("ja1", "ja2", "ja3"), ("zh",)):
                long = [u["topic"] for m in mails for u in p[m]
                        if u["kind"] in ("passage_blank", "reading", "clause_blank") and "短文" not in u["part"]]
                self.assertEqual(len(long), len(set(long)))

    def test_each_part_covers_all_topics(self):
        seen = {}
        for p in plans(20):
            for us in p.values():
                for u in us:
                    seen.setdefault(u["part"], set()).add(u["topic"])
        for part, topics in seen.items():
            self.assertEqual(len(topics), 18, part)

    def test_grammar_not_repeated_until_cycle_ends(self):
        for mails, size in ((("en",), len(syllabus.EN_GRAMMAR)), (("ja1",), len(syllabus.JA_GRAMMAR))):
            points = [q["focus"] for p in plans(30) for m in mails for u in p[m] for q in u["questions"] if q["focus"].startswith("문법")]
            self.assertEqual(len(set(points[:size])), size)

    def test_consecutive_sets_differ(self):
        ps = plans(30)
        for a, b in zip(ps, ps[1:]):
            for m in plan.MAILS:
                same = [x["id"] for x, y in zip(a[m], b[m]) if x["topic"] == y["topic"]]
                self.assertEqual(same, [], m)


JA = {"t": "会議の資料を作る。", "r": "かいぎのしりょうをつくる。", "ko": "해석", "a": "분석"}
ZH = {"t": "他每天都坚持跑步。", "r": "Tā měitiān dōu jiānchí pǎobù.", "ko": "해석", "a": "분석"}
EN = {"t": "The manager approved the plan.", "ko": "해석", "a": "분석"}


def put(right, answer, wrong=("x", "y", "z")):
    c = list(wrong)
    c.insert(answer - 1, right)
    return c


def example(mail):
    """계획에 맞는 최소 문서. 모든 문제 형식을 한 번씩 거친다."""
    base = {"en": EN, "zh": ZH}.get(mail, JA)
    blank = {"en": "approved", "zh": "坚持"}.get(mail, "資料")
    units = []
    for u in plan.make_plan(DAY)["mails"][mail]:
        kind, sents, qs = u["kind"], [copy.deepcopy(base)], []
        unit = {"id": u["id"], "sents": sents}
        for i, p in enumerate(u["questions"]):
            q = {"tested": f"{u['id']}-{i}", "why": "이유", "choices_ko": list("가나다라")}
            if base is not EN and kind in build.WITH_READINGS:
                q["choices_r"] = [base["r"]] * 4 if kind == "usage" else ["しりょう"] * 4
            a = p.get("answer")
            if kind in ("blank", "passage_blank"):
                sents[:] = [copy.deepcopy(base) for _ in u["questions"]]
                q.update(blank=blank, s=i + 1, choices=put(blank, a))
            elif kind == "reading_choice":
                q.update(mark="会議", choices=put("かいぎ", a, ("がいぎ", "かいき", "がいき")))
            elif kind == "writing_choice":
                q.update(mark="会議", kana="かいぎ", choices=put("会議", a))
            elif kind == "underline":
                q.update(mark="資料", choices=list("abcd"))
            elif kind == "usage":
                q.update(word="資料", choices=put(JA["t"], a))
            elif kind == "scramble":
                frags = ["会議の", "資料", "を", "作る"]
                star, rest = frags[p["star"] - 1], [f for k, f in enumerate(frags) if k != p["star"] - 1]
                q["choices"] = put(star, a, rest[::-1])
                q["order"] = [q["choices"].index(f) + 1 for f in frags]
            elif kind == "bank":
                w = ["跑步", "坚持", "每天", "都", "他"][a - 1]
                q.update(blank=w)
            elif kind == "clause_blank":
                names = ["跑步", "坚持", "每天"]
                unit.update(options=names, options_ko=list("가나다"), options_r=["pǎobù", "jiānchí", "měitiān"])
                q.update(blank=names[a - 1])
            elif kind == "reading":
                q.update(stem="問", stem_r="wèn" if base is ZH else "とい", stem_ko="질문", choices=list("abcd"), mark=blank)
            elif kind == "make_sentence":
                q.update(scene="장면", word="坚持")
            elif kind == "essay":
                sents[:] = [copy.deepcopy(ZH) for _ in range(12)]
                q.update(stem="写", stem_r="xiě", stem_ko="쓰기")
            qs.append(q)
        if "각각" in u.get("length", ""):
            sents[:] = [{**copy.deepcopy(JA), **({"h": h} if h else {})} for h in ["A", *[""] * 29, "B", *[""] * 29]]
        unit["questions"] = qs
        units.append(unit)
    word = {"w": "会議", "r": "かいぎ", "ko": "회의"} if base is JA else {"w": "坚持", "r": "jiānchí", "ko": "지속하다"}
    return {"units": units, "words": [word] * 60}


def errors(mail, change=lambda d: None, history=()):
    d = example(mail)
    change(d)
    return build.check(mail, d, plan.make_plan(DAY)["mails"][mail], history)[1]


class CheckTest(unittest.TestCase):
    def test_valid_documents_render(self):
        for mail in plan.MAILS:
            units, errs, _ = build.check(mail, example(mail), plan.make_plan(DAY)["mails"][mail])
            self.assertEqual(errs, [], mail)
            page = build.render(mail, DAY, 1, units, example(mail)["words"])
            sheet = page.split("여기부터 정답입니다")[0]
            for secret in ("해석", "이유", "정답 ", "かいぎのしりょう"):
                self.assertNotIn(secret, sheet, mail)
            for u in units:
                for q in u["questions"]:
                    self.assertIn(f"<b>{q['no']}. ", page.split("3. 문제별 해설")[1])

    def bad(self, mail, change):
        self.assertTrue(errors(mail, change))

    def test_wrong_answers_are_caught(self):
        for mail, i in (("en", 0), ("ja1", 0), ("ja1", 5), ("ja1", 10), ("ja1", 25), ("ja1", 35)):
            self.bad(mail, lambda d: d["units"][i]["questions"][0]["choices"].reverse())
        self.bad("zh", lambda d: d["units"][0]["questions"][0].update(blank="没有"))

    def test_bad_readings_missing_units_and_words(self):
        self.bad("ja1", lambda d: d["units"][0]["sents"][0].update(r="かいぎのしりょうつくる。"))
        self.bad("ja1", lambda d: d["units"][0]["sents"][0].update(r="かいぎの資料をつくる。"))
        self.bad("zh", lambda d: d["units"][0]["sents"][0].update(r="Tā měitiān dōu jiānchí."))
        self.bad("ja2", lambda d: d["units"].pop())
        self.bad("ja3", lambda d: d["words"].clear())
        self.bad("zh", lambda d: d["units"][-1]["sents"].__delitem__(slice(1, None)))

    def test_question_and_choice_readings_are_required(self):
        self.bad("ja2", lambda d: d["units"][0]["questions"][0].pop("stem_r"))
        self.bad("ja1", lambda d: d["units"][25]["questions"][0].pop("choices_r"))
        self.bad("ja1", lambda d: d["units"][25]["questions"][0]["choices_r"].reverse() or
                 d["units"][25]["questions"][0]["choices_r"].__setitem__(d["units"][25]["questions"][0]["choices"].index(JA["t"]), "ちがう。"))
        self.bad("zh", lambda d: next(u for u in d["units"] if "options_r" in u).update(options_r=["hǎo"] * 3))

    def test_analysis_is_inside_explanations_except_english(self):
        for mail in plan.MAILS:
            units, _, _ = build.check(mail, example(mail), plan.make_plan(DAY)["mails"][mail])
            page = build.render(mail, DAY, 1, units, example(mail)["words"])
            self.assertEqual("문장 분석</h2>" in page, mail == "en")
            part = page.split("문제별 해설</h2>")[1].split("<h2>")[0]
            self.assertEqual("분석</small>" in part, mail != "en")

    def test_shifted_heading_is_caught(self):
        def shift(d):
            s = d["units"][0]["sents"]
            s[38]["h"] = s[30].pop("h")
        self.bad("ja3", shift)

    def test_wrong_tone_is_warning(self):
        d = example("zh")
        d["units"][0]["sents"][0]["r"] = "Tà měitiān dōu jiānchí pǎobù."
        _, e, w = build.check("zh", d, plan.make_plan(DAY)["mails"]["zh"])
        self.assertEqual(e, [])
        self.assertTrue(any("성조" in x for x in w))

    def test_sheet_hides_answers(self):
        units, _, _ = build.check("ja1", example("ja1"), plan.make_plan(DAY)["mails"]["ja1"])
        by = {u["kind"]: u for u in units}
        self.assertNotIn("資料", build.single(by["blank"], by["blank"]["questions"][0]))
        self.assertIn("<u>かいぎ</u>", build.single(by["writing_choice"], by["writing_choice"]["questions"][0]))
        self.assertIn("＿★＿", build.single(by["scramble"], by["scramble"]["questions"][0]))


if __name__ == "__main__":
    unittest.main()
