import threading
import time

import numpy as np
import pytest

from dictation.recorder import MicFrozen, Recorder


class FakeStream:
    def __init__(self, hang: bool = False) -> None:
        self._release = threading.Event()
        self.hang = hang
        self.closed = False

    def stop(self) -> None:
        if self.hang:
            self._release.wait()  # like the CoreAudio deadlock: never returns on its own

    def close(self) -> None:
        self.closed = True

    def unstick(self) -> None:
        self._release.set()


def recorder_with(stream: FakeStream, chunks: list[np.ndarray]) -> Recorder:
    rec = Recorder()
    rec._stream = stream
    rec._chunks = chunks
    return rec


def test_stop_returns_audio():
    stream = FakeStream()
    rec = recorder_with(stream, [np.ones((4, 1), dtype=np.float32), np.zeros((2, 1), dtype=np.float32)])
    audio = rec.stop(timeout=1)
    assert audio.tolist() == [1, 1, 1, 1, 0, 0]
    assert stream.closed
    assert rec._stream is None


def test_stop_without_audio_returns_empty():
    assert len(recorder_with(FakeStream(), []).stop(timeout=1)) == 0


def test_hung_stop_raises_with_the_audio_heard_so_far():
    stream = FakeStream(hang=True)
    rec = recorder_with(stream, [np.full((3, 1), 0.5, dtype=np.float32)])
    started = time.monotonic()
    with pytest.raises(MicFrozen) as caught:
        rec.stop(timeout=0.2)
    assert time.monotonic() - started < 1
    assert caught.value.audio.tolist() == [0.5, 0.5, 0.5]
    assert rec._stream is None  # the stuck stream is dropped, not retried
    stream.unstick()


def test_hung_stop_with_nothing_heard_has_empty_audio():
    stream = FakeStream(hang=True)
    with pytest.raises(MicFrozen) as caught:
        recorder_with(stream, []).stop(timeout=0.1)
    assert len(caught.value.audio) == 0
    stream.unstick()


def test_notice_is_shown_once(tmp_path, monkeypatch):
    from dictation import app

    monkeypatch.setattr(app, "NOTICE_FILE", tmp_path / "logs" / "pending-notice.txt")
    assert app._take_notice() == ""
    app._write_notice("Last recording lost (mic froze)")
    assert app._take_notice() == "Last recording lost (mic froze)"
    assert app._take_notice() == ""
