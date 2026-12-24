"""듣기 대본을 음성(mp3)으로 만든다.

사용: python scripts/audio.py 파일.pdf 결과.mp3   (PDF 안의 listening.json을 읽는다)
목소리는 Microsoft 음성 서비스(edge-tts)를 쓴다. 대본 문장만 전송한다.
"""
import asyncio
import json
import sys
from pathlib import Path

# 음성 서비스의 형식(24kHz, 48kbps, 모노)과 같은 무음 한 프레임. 그대로 이어 붙일 수 있다.
HEADER = bytes.fromhex("fff364c4")
SILENCE = HEADER + bytes(140)
FRAME, BYTES_PER_SECOND = 0.024, 6000

# 이름: (목소리, 음높이). 대화마다 돌아가며 쓰므로 영어는 미국·영국·호주 발음이 섞인다.
VOICES = {
    "en": {"N": [("en-US-AndrewNeural", 0)],
           "W": [("en-US-JennyNeural", 0), ("en-GB-HollieNeural", 0), ("en-US-AvaNeural", 0), ("en-AU-NatashaNeural", 0)],
           "M": [("en-US-GuyNeural", 0), ("en-US-BrianNeural", 0), ("en-GB-OliverNeural", 0), ("en-US-ChristopherNeural", 0)]},
    "ja": {"N": [("ja-JP-NanamiNeural", 0)], "W": [("ja-JP-NanamiNeural", 12), ("ja-JP-NanamiNeural", -22)],
           "M": [("ja-JP-KeitaNeural", 0), ("ja-JP-KeitaNeural", -16)]},
    "zh": {"N": [("zh-CN-YunyangNeural", 0)], "W": [("zh-CN-XiaoxiaoNeural", 0), ("zh-CN-XiaoyiNeural", 0)],
           "M": [("zh-CN-YunxiNeural", 0), ("zh-CN-YunjianNeural", 0)]},
}
RATE = {"en": 0, "ja": -5, "zh": -12}
OPENING = {"en": "Listening test.", "ja": "聴解の問題を始めます。", "zh": "听力考试现在开始。"}
CLOSING = {"en": "This is the end of the listening test.", "ja": "これで聴解の問題を終わります。", "zh": "听力考试现在结束。"}
ZH_PARTS = {"듣기 짧은 대화": "第一部分，短对话。", "듣기 긴 대화": "第二部分，长对话。", "듣기 단문 이해": "第三部分，短文。"}
THINK = 8  # 문제마다 답을 고르는 시간(초)


def spoken_part(lang, part):
    return {"en": f"{part[:6]}.", "ja": f"{part.split()[0]}。", "zh": ZH_PARTS.get(part, part)}[lang]


def number(lang, nos):
    a, b = nos[0], nos[-1]
    if a == b:
        return {"en": f"Number {a}.", "ja": f"{a}番。", "zh": f"第{a}题。"}[lang]
    return {"en": f"Questions {a} through {b}.", "ja": f"{a}番と{b}番。", "zh": f"第{a}到{b}题。"}[lang]


def script(lang, units):
    """시험 순서대로 읽을 말의 목록 [목소리, 음높이, 문장, 뒤의 쉬는 시간]을 만든다."""
    lines, part = [], None

    def say(v, text, pause, turn=0):
        pool = VOICES[lang][v[0]]
        voice, pitch = pool[(turn + (len(v) > 1)) % len(pool)]
        lines.append([voice, pitch, text, pause])

    def choices(q, v, turn):
        for i, c in enumerate(q["choices"]):
            say("N", f"{'ABCD'[i]}." if lang == "en" else f"{i + 1}" + "。", 0.2)
            say(v, c, 0.9, turn)

    say("N", OPENING[lang], 2)
    for turn, u in enumerate(units):
        if u["part"] != part:
            part = u["part"]
            say("N", spoken_part(lang, part), 2)
        qs, ask = u["questions"], u.get("ask", [])
        say("N", number(lang, [q["no"] for q in qs]), 1)
        if u.get("intro"):
            say("N", u["intro"]["t"], 0.8)
        if "before" in ask:
            say("N", qs[0]["stem"], 6)  # 인쇄된 보기를 읽는 시간
        if u["style"] != "photo":
            for s in u["sents"]:
                say(s["v"], s["t"], 0.45, turn)
            lines[-1][3] = 1.5
        for q in qs:
            if len(qs) > 1:
                say("N", number(lang, [q["no"]]), 0.4)
            if "after" in ask:
                say("N", q["stem"], 1)
            if u["style"] == "photo":
                choices(q, u["sents"][0]["v"], turn)
            elif u["style"] == "response":
                choices(q, "M" if u["sents"][0]["v"][0] == "W" else "W", turn)
            elif u.get("say"):
                choices(q, "N", turn)
            lines[-1][3] = THINK
    say("N", CLOSING[lang], 1)
    return {"lang": lang, "lines": lines}


def silence(seconds):
    return SILENCE * round(seconds / FRAME)


async def speak(voice, pitch, text, rate, gate):
    import edge_tts
    for attempt in range(4):
        try:
            async with gate:
                talk = edge_tts.Communicate(text, voice, rate=f"{rate:+d}%", pitch=f"{pitch:+d}Hz")
                data = b"".join([c["data"] async for c in talk.stream() if c["type"] == "audio"])
            if data.startswith(HEADER[:3]) and len(data) % len(SILENCE) == 0:
                return data
            problem = f"음성 형식이 다름({len(data)}바이트)"
        except Exception as e:  # 통신 오류의 종류가 많아 모두 다시 시도한다
            problem = repr(e)
        await asyncio.sleep(2 * attempt + 1)
    raise RuntimeError(f"음성을 만들지 못함: {voice} '{text[:40]}' {problem}")


async def synthesize(doc):
    gate, rate = asyncio.Semaphore(6), RATE[doc["lang"]]
    wanted = list(dict.fromkeys((v, p, t) for v, p, t, _ in doc["lines"]))  # 같은 말은 한 번만 만든다
    made = dict(zip(wanted, await asyncio.gather(*(speak(*w, rate, gate) for w in wanted))))
    return b"".join(made[v, p, t] + silence(pause) for v, p, t, pause in doc["lines"])


def read_script(pdf, name="listening.json"):
    """PDF 안의 음성 대본(listening.json)이나 듣기 문제 원본(source.json). 없으면 None."""
    from pypdf import PdfReader
    found = PdfReader(str(pdf)).attachments.get(name)
    return json.loads(found[0]) if found else None


def make(doc, target):
    data = asyncio.run(synthesize(doc))
    part = target.with_name(target.name + ".part")
    part.write_bytes(data)
    part.replace(target)
    return len(data) / BYTES_PER_SECOND


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    seconds = make(read_script(Path(sys.argv[1])), Path(sys.argv[2]))
    print(f"OK    {sys.argv[2]} ({seconds / 60:.1f}분)")
