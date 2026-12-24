import copy
import datetime as dt
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import build
import plan

DAY = dt.date(2026, 12, 25)


def zh_doc():
    p = plan.make_plan(DAY)["zh"]
    s = {"text": "虽然工作很忙，但是他每天都坚持跑步。",
         "reading": "Suīrán gōngzuò hěn máng, dànshì tā měitiān dōu jiānchí pǎobù.",
         "ko": "해석", "structure": [{"role": "주어", "part": "他"}],
         "grammar": {"point": "虽然 A, 但是 B", "note": "비록"},
         "words": [{"w": w, "r": r, "ko": "뜻"} for w, r in [
             ("虽然", "suīrán"), ("工作", "gōngzuò"), ("很", "hěn"), ("忙", "máng"), ("但是", "dànshì"),
             ("他", "tā"), ("每天", "měitiān"), ("都", "dōu"), ("坚持", "jiānchí"), ("跑步", "pǎobù")]]}
    qs = []
    for t, a in zip(p["question_types"], p["answers"]):
        q = {"type": t, "stem": "问", "stem_ko": "질문", "choices": list("甲乙丙丁"),
             "choices_ko": list("가나다라"), "answer": a, "explanation": "해설"}
        if t == "빈칸 추론":
            q["blank"] = {"sentence": 4, "text": "坚持"}
            q["choices"][a - 1] = "坚持"
        qs.append(q)
    return p, {"topic": p["topic"], "genre": p["genre"], "title": "跑步", "title_ko": "달리기",
               "summary_ko": "요지", "sentences": [copy.deepcopy(s) for _ in range(10)], "questions": qs}


class PlanTest(unittest.TestCase):
    def test_matches_requested_table(self):
        got = [[plan.make_plan(DAY + dt.timedelta(n))[k]["topic"] for k in ("zh", "en", "ja")] for n in (0, 6, 9)]
        self.assertEqual(got, [["스포츠", "과학", "철학"], ["과학", "철학", "스포츠"], ["법률", "기술", "사회"]])

    def test_rotation_for_a_year(self):
        prev = None
        for n in range(365):
            p = plan.make_plan(DAY + dt.timedelta(n))
            self.assertEqual(len({p[k]["topic"] for k in ("zh", "en", "ja")}), 3)
            if prev:
                for k in ("zh", "en", "ja"):
                    self.assertNotEqual(p[k]["topic"], prev[k]["topic"])
            prev = p

    def test_same_topic_returns_with_new_genre(self):
        for k in ("zh", "en", "ja"):
            a, b = (plan.make_plan(DAY + dt.timedelta(n))[k] for n in (0, 18))
            self.assertEqual(a["topic"], b["topic"])
            self.assertNotEqual(a["genre"], b["genre"])


class CheckTest(unittest.TestCase):
    def errs(self, change=lambda d: None, history=()):
        p, d = zh_doc()
        change(d)
        return build.check("zh", d, p, history)

    def test_valid(self):
        self.assertEqual(self.errs(), ([], []))

    def test_wrong_syllable_is_error(self):
        e, _ = self.errs(lambda d: d["sentences"][0].update(reading="Suīrán gōngzuò hěn máng, dànshì tā měitiān dōu jiānchí."))
        self.assertTrue(any("병음" in x for x in e))

    def test_wrong_tone_is_warning(self):
        _, w = self.errs(lambda d: d["sentences"][0]["words"][2].update(r="hèn"))
        self.assertTrue(any("성조" in x for x in w))

    def test_missing_word_missing_sentence_and_wrong_answer(self):
        self.assertTrue(self.errs(lambda d: d["sentences"][0]["words"].pop())[0])
        self.assertTrue(self.errs(lambda d: d["sentences"].pop())[0])
        self.assertTrue(self.errs(lambda d: d["questions"][0].update(answer=9))[0])

    def test_repeated_passage(self):
        _, old = zh_doc()
        self.assertTrue(self.errs(history=[("2026-12-01", old)])[0])

    def test_kana(self):
        self.assertTrue(build.kana_matches("彼はテレビを見た。", "かれはてれびをみた。"))
        self.assertFalse(build.kana_matches("彼はテレビを見た。", "かれはてれびみた。"))

    def test_blank_hidden_only_on_problem_sheet(self):
        _, d = zh_doc()
        sheet = build.problem("zh", d)
        line = next(x for x in sheet.splitlines() if x.startswith("<p>4."))
        self.assertIn("＿＿", line)
        self.assertNotIn("坚持", line)
        self.assertNotIn("정답", sheet)
        self.assertIn("坚持", build.analysis("zh", d))

    def test_insert_question(self):
        _, d = zh_doc()
        d["questions"] = [{"type": "문장 삽입", "stem": "问", "stem_ko": "질문", "choices": ["[①]", "[②]", "[③]", "[④]"],
                           "choices_ko": ["①", "②", "③", "④"], "answer": 2, "explanation": "해설",
                           "insert": {"text": "新句子", "ko": "새 문장", "after": [2, 4, 6, 8]}}]
        self.assertIn("新句子", build.problem("zh", d))
        page = build.analysis("zh", d)
        self.assertIn("삽입 문장: 새 문장", page)
        self.assertNotIn("① ①", page)


if __name__ == "__main__":
    unittest.main()
