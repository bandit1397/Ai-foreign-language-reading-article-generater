"""오늘의 출제 계획(분야·글 형식·문제 유형·정답 위치)과 중복 방지 목록을 출력한다.

사용: python scripts/plan.py [YYYY-MM-DD]   (생략 시 한국 시간 오늘)
날짜만으로 계산하므로 언제 다시 실행해도 같은 계획이 나온다.
"""
import datetime as dt
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ARCHIVE = ROOT / "archive"
START = dt.date(2026, 12, 25)
KST = dt.timezone(dt.timedelta(hours=9))

TOPICS = ["스포츠", "문학", "정치", "사회", "경제", "역사", "과학", "환경", "건강",
          "법률", "문화", "심리", "철학", "교육", "국제관계", "기술", "예술", "지리"]
OFFSET = {"zh": 0, "en": 6, "ja": 12}  # 같은 날 세 언어의 분야가 항상 다르다

# 형식의 개수는 18과 서로소: 같은 분야가 돌아와도 글의 형식이 달라진다.
GENRES = {
    "zh": ["생활 이야기(일화)", "설명문", "의견을 말하는 글", "인물 소개·경험담", "안내·소개글"],
    "en": ["비즈니스 이메일", "광고문", "공지문(Notice)", "신문·업계지 기사", "사내 메모(Memo)",
           "복수 지문(이메일 + 답장 또는 공지 + 이메일)", "웹페이지 안내·고객 후기"],
    "ja": ["설명문", "논설문", "수필", "안내문", "신문 칼럼"],
}

TYPES = ["중심 내용", "세부 내용", "빈칸 추론", "필자의 의도", "문장 삽입", "지시어·어휘 의미"]
TYPE_SETS = [
    ["중심 내용", "빈칸 추론", "지시어·어휘 의미"],
    ["세부 내용", "필자의 의도", "문장 삽입"],
    ["중심 내용", "세부 내용", "빈칸 추론"],
    ["필자의 의도", "지시어·어휘 의미", "세부 내용"],
    ["중심 내용", "문장 삽입", "지시어·어휘 의미"],
]


def today():
    return dt.datetime.now(KST).date()


def make_plan(day):
    n = (day - START).days
    plan = {"date": day.isoformat(), "weekday": "월화수목금토일"[day.weekday()]}
    for i, lang in enumerate(("zh", "en", "ja")):
        rng = random.Random(f"{day}-{lang}")
        plan[lang] = {
            "topic": TOPICS[(n + OFFSET[lang]) % 18],
            "genre": GENRES[lang][n % len(GENRES[lang])],
            "question_types": TYPE_SETS[(n + i * 2) % len(TYPE_SETS)],
            "answers": rng.sample([1, 2, 3, 4], 3),
        }
    return plan


def load_history(lang, before, limit=60):
    """지정한 날짜 이전의 지문을 최신순으로 돌려준다."""
    files = sorted(ARCHIVE.glob(f"????-??-??/{lang}.json"), reverse=True)
    files = [f for f in files if f.parent.name < str(before)][:limit]
    return [(f.parent.name, json.loads(f.read_text(encoding="utf-8"))) for f in files]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    day = dt.date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else today()
    plan = make_plan(day)
    for lang in ("zh", "en", "ja"):
        plan[lang]["avoid"] = [
            f"{d} [{x['topic']}] {x['title']} - {x['summary_ko']}"
            for d, x in load_history(lang, day)]
        plan[lang]["recent_grammar"] = [
            s["grammar"]["point"] for _, x in load_history(lang, day, 7) for s in x["sentences"]]
    print(json.dumps(plan, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
