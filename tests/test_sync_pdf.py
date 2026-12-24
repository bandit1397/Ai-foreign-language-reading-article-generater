import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import sync_pdf as S

PDF = b"%PDF-1.4\nx\n%%EOF\n"


class SyncTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.src = self.dir / "src"
        self.src.mkdir()

    def names(self):
        return sorted(p.name for p in self.dir.iterdir() if p.is_file())

    def test_latest_send_day(self):
        for now, want in (("2026-12-27T08:59", "2026-12-24"), ("2026-12-27T09:00", "2026-12-27"),
                          ("2026-12-29T23:00", "2026-12-27"), ("2026-12-30T10:00", "2026-12-30")):
            self.assertEqual(str(S.latest_send_day(dt.datetime.fromisoformat(now))), want)

    def test_replaces_only_languages_that_arrived_intact(self):
        for lang in S.LANGS:
            (self.dir / f"2026-12-24_{lang}.pdf").write_bytes(PDF)
        for name in ("내 필기.pdf", "2026-12-24_영어 필기.pdf"):
            (self.dir / name).write_bytes(PDF)
        good, bad = self.src / "a.pdf", self.src / "b.pdf"
        good.write_bytes(PDF)
        bad.write_bytes(PDF[:8])
        found = [("2026-12-27_영어.pdf", len(PDF), good), ("2026-12-27_일본어.pdf", len(PDF), bad)]
        self.assertEqual(S.install(self.dir, "2026-12-27", found), ["영어"])
        S.remove_old(self.dir, "2026-12-27")
        self.assertEqual(self.names(), sorted(["2026-12-27_영어.pdf", "2026-12-24_일본어.pdf", "2026-12-24_중국어.pdf",
                                               "내 필기.pdf", "2026-12-24_영어 필기.pdf"]))

    def test_audio_is_made_then_old_audio_removed(self):
        for name in ("2026-12-24_영어_듣기.mp3", "2026-12-24_일본어_듣기.mp3", "2026-12-27_영어.pdf", "2026-12-27_일본어.pdf"):
            (self.dir / name).write_bytes(PDF)

        def make(doc, target):
            if "일본어" in target.name:
                raise RuntimeError("연결 실패")
            target.write_bytes(b"x")
            return 60
        with mock.patch.object(S.audio, "read_script", return_value={"lines": []}), mock.patch.object(S.audio, "make", make):
            self.assertEqual(S.make_audio(self.dir, "2026-12-27"), ["일본어"])
        S.remove_old(self.dir, "2026-12-27")
        self.assertEqual(self.names(), sorted(["2026-12-27_영어.pdf", "2026-12-27_일본어.pdf", "2026-12-27_영어_듣기.mp3",
                                               "2026-12-24_일본어_듣기.mp3"]))

    def test_listening_pdf_does_not_overwrite_the_main_pdf(self):
        found = []
        for i, name in enumerate(("2026-12-27_영어.pdf", "2026-12-27_영어_듣기.pdf")):
            path = self.src / f"{i}.pdf"
            path.write_bytes(PDF + b"\n" * i)
            found.append((name, len(PDF) + i, path))
        for order in (found, found[::-1]):
            for i, (_, _, path) in enumerate(found):
                path.write_bytes(PDF + b"\n" * i)
            S.install(self.dir, "2026-12-27", order)
            self.assertEqual([(self.dir / n).stat().st_size - len(PDF) for n, _, _ in found], [0, 1])

    def test_old_listening_pdf_is_replaced(self):
        for name in ("2026-12-24_영어_듣기.pdf", "2026-12-27_영어_듣기.pdf", "2026-12-24_일본어_듣기.pdf", "2026-12-27_일본어.pdf"):
            (self.dir / name).write_bytes(PDF)
        S.remove_old(self.dir, "2026-12-27")
        self.assertEqual(self.names(), sorted(["2026-12-27_영어_듣기.pdf", "2026-12-24_일본어_듣기.pdf", "2026-12-27_일본어.pdf"]))

    def test_nothing_is_removed_without_new_files(self):
        (self.dir / "2026-12-24_영어.pdf").write_bytes(PDF)
        S.remove_old(self.dir, "2026-12-27")
        self.assertEqual(self.names(), ["2026-12-24_영어.pdf"])

    def test_reads_tool_results_not_model_text(self):
        text = '"2026-12-27_영어.pdf" (application/pdf, 1,234 bytes).\nsaved to C:\\a b\\x.pdf'
        def line(kind, block):
            return json.dumps({"type": kind, "message": {"content": [block]}})
        stream = "\n".join(["warning", line("assistant", {"type": "text", "text": text}),
                            line("user", {"type": "tool_result", "content": [{"type": "text", "text": text}]})])
        self.assertEqual(S.downloads(stream), [("2026-12-27_영어.pdf", 1234, Path("C:\\a b\\x.pdf"))])


if __name__ == "__main__":
    unittest.main()
