import copy
import datetime as dt
import sys
import unittest
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import audio
import build
import plan
import syllabus
from test_build import EN, JA, ZH, put

DAY = plan.START


def plans(count):
    return [plan.make_plan(DAY + dt.timedelta(3 * i))["listening"] for i in range(count)]


def example(mail):
    base = {"enl": EN, "zhl": ZH}.get(mail, JA)
    units = []
    for u in plan.make_plan(DAY)["listening"][mail]:
        talk = u["style"] == "talk"
        sents = [{**copy.deepcopy(base), "v": v} for v in (["W", "M", "M2"] * 12 if talk else ["W"])]
        qs = []
        for i, p in enumerate(u["questions"]):
            q = {"tested": f"t{i}", "why": "이유", "choices": put(base["t"], p["answer"], ("x", "y", "z")[:u["choices"] - 1]),
                 "choices_ko": list("가나다라")[:u["choices"]]}
            if base is not EN:
                q["choices_r"] = [base["r"]] * u["choices"]
            if talk:
                q.update(stem="問", stem_r="wèn" if base is ZH else "とい", stem_ko="질문")
            qs.append(q)
        unit = {"id": u["id"], "title_ko": "제목", "scene": "장면", "sents": sents, "questions": qs}
        if base is JA:
            unit["intro"] = {k: JA[k] for k in ("t", "r", "ko")}
        units.append(unit)
    word = {"w": "会議", "r": "かいぎ", "ko": "회의"} if base is JA else {"w": "坚持", "r": "jiānchí", "ko": "지속하다"}
    return {"units": units, "words": [word] * 40}


def check(mail, change=lambda d: None):
    d = example(mail)
    change(d)
    return build.check(mail, d, plan.make_plan(DAY)["listening"][mail])


class ListeningTest(unittest.TestCase):
    def test_five_questions_per_part_and_all_topics(self):
        seen = {}
        for p in plans(20):
            self.assertEqual([len({u["part"] for u in p[m]}) for m in p], [4, 5, 3])
            for units in p.values():
                self.assertEqual(set(Counter(u["part"] for u in units for _ in u["questions"]).values()), {5})
                self.assertEqual([q["no"] for u in units for q in u["questions"]], list(range(1, 1 + sum(len(u["questions"]) for u in units))))
                for u in units:
                    self.assertTrue(all(1 <= q["answer"] <= u["choices"] for q in u["questions"]))
                    seen.setdefault(u["part"], set()).add(u["topic"])
        for part, topics in seen.items():
            self.assertEqual(topics, set(syllabus.TOPICS), part)

    def test_reading_plan_is_unchanged_by_listening(self):
        self.assertEqual(list(plan.make_plan(DAY)["mails"]), list(plan.MAILS))

    def test_sheet_hides_what_is_only_heard(self):
        for mail in plan.LISTENING:
            units, errors, _ = check(mail)
            self.assertEqual(errors, [], mail)
            sheet, rest = build.render(mail, DAY, 1, units, example(mail)["words"]).split("여기부터 정답입니다")
            self.assertEqual("問" in sheet.replace("問題", ""), mail == "enl")  # 토익 Part 3·4만 질문을 인쇄한다
            self.assertNotIn("해석", sheet)
            self.assertEqual(rest.count("[분석]"), sum(len(u["sents"]) for u in units))
            if mail == "enl":
                self.assertNotIn("①", sheet + rest)

    def test_mistakes_are_caught(self):
        for mail, change in (
                ("enl", lambda d: d["units"][0]["sents"][0].pop("v")),
                ("enl", lambda d: d["units"][0]["questions"][0]["choices"].reverse()),
                ("enl", lambda d: d["units"][5]["questions"][0]["choices"].append("w")),
                ("jal", lambda d: d["units"][0].pop("intro")),
                ("jal", lambda d: d["units"][0]["questions"][0].pop("choices_r")),
                ("zhl", lambda d: [s.update(v="W") for s in d["units"][0]["sents"]]),
                ("zhl", lambda d: d["units"][0]["sents"][0].update(t="男：他每天都坚持跑步。")),
                ("zhl", lambda d: d["units"][0]["questions"][0].pop("stem"))):
            self.assertTrue(check(mail, change)[1], mail)

    def test_script_reads_the_exam_in_order(self):
        for mail in plan.LISTENING:
            units, _, _ = check(mail)
            lines = audio.script(mail[:2], units)["lines"]
            count = sum(len(u["questions"]) for u in units)
            self.assertEqual(sum(p == audio.THINK for *_, p in lines), count, mail)
            for v, _, text, _ in lines:
                self.assertTrue(text and v[:2] == mail[:2])
        spoken = [t for _, _, t, _ in lines]
        self.assertEqual(spoken.count("問"), count)  # 중국어는 질문을 한 번씩 읽는다

    def test_silence_length(self):
        self.assertAlmostEqual(len(audio.silence(8)) / audio.BYTES_PER_SECOND, 8, delta=0.03)


if __name__ == "__main__":
    unittest.main()
