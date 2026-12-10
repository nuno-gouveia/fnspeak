"""Microphone capture while the dictation key is held."""

import threading

import numpy as np
import sounddevice as sd

from . import config


class Recorder:
    def __init__(self) -> None:
        self._chunks: list[np.ndarray] = []
        self._lock = threading.Lock()
        self._stream: sd.InputStream | None = None
        self.level = 0.0  # latest mic level, 0..1, for the island's bars

    def start(self) -> None:
        with self._lock:
            self._chunks = []
        self.level = 0.0
        try:
            self._open()
        except sd.PortAudioError:
            # After sleep or a device reconnect, PortAudio's cached device list is stale (error -9986).
            # Reload it and try once more; a second failure goes up as before.
            _reset_portaudio()
            self._open()

    def _open(self) -> None:
        stream = sd.InputStream(samplerate=config.SAMPLE_RATE, channels=1, dtype="float32", callback=self._on_audio)
        try:
            stream.start()
        except Exception:
            stream.close()
            raise
        self._stream = stream

    def stop(self) -> np.ndarray:
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None
        with self._lock:
            if not self._chunks:
                return np.zeros(0, dtype=np.float32)
            return np.concatenate(self._chunks).flatten()

    def _on_audio(self, indata, _frames, _time, _status) -> None:
        with self._lock:
            self._chunks.append(indata.copy())
        rms = float(np.sqrt(np.mean(indata**2)))
        self.level = min(1.0, rms * 12)


def _reset_portaudio() -> None:
    """Restart PortAudio so it reads the current device list.

    Uses sounddevice internals (checked against 0.5.6). If a future version renames them, the retry fails and the app
    shows "Microphone unavailable", as it did before this fix.
    """
    sd._terminate()
    sd._initialize()
