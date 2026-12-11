"""Logging helpers. Runs anywhere: logs.py has no macOS dependency."""

import io
import re

from dictation import logs

STAMP = r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d{3} "


def test_every_line_gets_a_timestamp():
    out = io.StringIO()
    stream = logs.TimestampedStream(out)
    stream.write("first line\nsecond ")
    stream.write("line continued\n")
    stream.write("Traceback (most recent call last):\n  File x\n")
    lines = out.getvalue().splitlines()
    assert len(lines) == 4
    assert all(re.match(STAMP, line) for line in lines)
    assert lines[1].endswith("second line continued")  # a line written in two parts gets one stamp


def test_trim_keeps_the_end_on_a_whole_line(tmp_path):
    path = tmp_path / "dictation.log"
    path.write_text("".join(f"line {i}\n" for i in range(1000)))
    assert logs.trim_log(path, max_bytes=1000, keep_bytes=200)
    text = path.read_text()
    assert text.startswith("[log trimmed")
    assert text.endswith("line 999\n")
    assert all(re.fullmatch(r"line \d+", line) for line in text.splitlines()[1:])


def test_small_or_missing_log_is_left_alone(tmp_path):
    path = tmp_path / "dictation.log"
    assert not logs.trim_log(path)
    path.write_text("short\n")
    assert not logs.trim_log(path, max_bytes=1000)
    assert path.read_text() == "short\n"


def test_guarded_logs_and_swallows(capsys):
    @logs.guarded("test callback", default="fallback")
    def boom():
        raise RuntimeError("mic gone")

    assert boom() == "fallback"
    out = capsys.readouterr().out
    assert "ERROR in test callback: RuntimeError: mic gone" in out
    assert "Traceback" in out


def test_guarded_passes_results_through():
    assert logs.guarded("ok")(lambda x: x * 2)(21) == 42


def test_watchdog_reports_a_stall_once_then_recovery():
    now = [0.0]
    dog = logs.Watchdog(post=lambda fn: None, stall_after=20, clock=lambda: now[0])
    now[0] = 10
    assert dog.check() is None
    now[0] = 25
    assert dog.check() == "stalled"
    now[0] = 40
    assert dog.check() is None  # still stuck: not logged again
    dog.answer()
    assert dog.check() == "recovered"
    assert dog.check() is None


def test_header_describes_the_run():
    text = logs.header()
    assert "fnspeak starting" in text
    assert "Settings: engine" in text
