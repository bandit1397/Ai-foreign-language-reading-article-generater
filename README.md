# TOEIC·JLPT N2·HSK 4급 실전 문제 에이전트

3일마다 아침 9시(한국 시간)에 실전 문제를 새로 만들어 이메일로 보냅니다. 첫 회는 2026-12-24입니다.

| 메일 | 구성 | 문제 |
|---|---|---|
| ① 영어 TOEIC | Part 5 · Part 6 · Part 7 | 5 + 5 + 5 |
| ② 일본어 N2 문자·어휘·문법 | 問題1~9 | 9유형 × 5 |
| ③ 일본어 N2 독해 1 | 短文 · 中文 | 5 + 5 |
| ④ 일본어 N2 독해 2 | 統合理解 · 主張理解 · 情報検索 | 5 + 5 + 5 |
| ⑤ 중국어 HSK 4급 | 단어 채우기 · 지문 이해 · 절 채우기 · 문장 쓰기 · 80자 글쓰기 | 5 + 5 + 5 + 5 + 1 |
| ⑥ PDF | 언어별 전체(독해+듣기) 3개와 듣기만 담은 3개 첨부 | ①~⑤의 내용 + 듣기 |

메일마다 **문제 → 정답표 → 해설 → 단어 정리 → 출제표** 순서입니다. 해설에는 문장마다 해석과 문장 분석을 함께 싣고, 일본어와 중국어는 문장·질문·보기의 발음도 붙입니다.

HSK는 2026년 7월 시행된 신형식을 따릅니다(汉考国际 「新版HSK（1-6级）考试结构与样题示例」). 사진 문제는 장면 설명으로 바꿨습니다.

## 골고루 나오게 하는 방법

분야와 문법은 AI가 고르지 않습니다. [`scripts/plan.py`](scripts/plan.py)가 [`scripts/syllabus.py`](scripts/syllabus.py)의 목록에서 회차별로 배정합니다.

- 매회 18개 분야가 모두 나오고, 연속한 회차에서 같은 자리의 분야는 항상 다르다.
- 모든 파트가 각각 18개 분야를 순환하고, 한 시험의 긴 지문끼리는 분야가 겹치지 않는다.
- 문법은 목록을 한 바퀴 다 돌기 전에는 같은 항목을 다시 내지 않는다.
- 정답 번호를 고르게 나눈다.

## 작동 방식

1. Claude 클라우드 예약 작업이 매일 9시에 날짜를 확인하고, 발송일에만 [`prompts/daily_prompt.md`](prompts/daily_prompt.md)를 따라 출제한다.
2. [`scripts/build.py`](scripts/build.py)가 문제 수, 정답과 원문의 일치, 병음, 히라가나 읽기, 단어 정리를 검사하고 메일을 만든다. 오류가 있으면 만들지 않는다.
3. [`scripts/pdf.py`](scripts/pdf.py)가 같은 내용을 언어별 PDF 세 개로 묶는다.
4. Gmail 커넥터로 발송하고 [`scripts/archive.sh`](scripts/archive.sh)가 `claude/daily-archive` 브랜치에 보관한다.

자동 검사는 형식과 발음의 어긋남을 잡습니다. 번역, 문법 설명, 오답의 적절성은 AI가 검수하므로 드물게 틀릴 수 있습니다.

## 바꾸고 싶을 때

- 분야·문법 목록·글의 종류: `scripts/syllabus.py`
- 문제 수·간격·시작일: `scripts/plan.py`
- 난이도·해설 방식: `prompts/daily_prompt.md`
- 시각·일시 중지: <https://claude.ai/code/routines>

```
pip install -r requirements.txt
python -m unittest discover tests
```

이 저장소는 공개입니다. 이메일 주소나 비밀번호를 넣지 마세요.

## 듣기

독해와 같은 날 듣기도 만들어 언어별 PDF 뒤쪽에 싣습니다. 영어 Part 1~4(20문제), 일본어 聴解 問題1~5(25문제), 중국어 듣기 대화·단문(15문제)이며 대본, 발음, 해석, 분석은 정답 뒤에 있습니다. 음성 대본은 PDF 안에 들어 있고, 음성(mp3)은 사용자 컴퓨터가 [`scripts/audio.py`](scripts/audio.py)로 만듭니다. 이때 대본 문장이 Microsoft 음성 서비스로 전송됩니다.

## 바탕화면 폴더에 최신 PDF와 음성 두기

`python scripts/sync_pdf.py`는 Gmail로 온 최신 회차 PDF 세 개를 이 폴더에 받고, 듣기 음성과 듣기만 담은 PDF를 만들고, 이전 회차 파일을 지웁니다. 새 파일이 온전히 생긴 것만 교체합니다. 사용자 컴퓨터의 작업 스케줄러가 실행하며, 기록은 `out/sync_pdf.log`에 남습니다. Claude Code 로그인과 Gmail 연결이 필요합니다.

준비: `python -m venv .venv`, `.venv/Scripts/python -m pip install -r requirements-audio.txt`
