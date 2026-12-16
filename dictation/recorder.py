"""Microphone capture while the dictation key is held."""

import threading

import numpy as np
import sounddevice as sd

from . import config


class MicFrozen(Exception):
    """Stopping the microphone hung inside CoreAudio. `audio` holds what was captured before the hang (may be empty).

    Seen when the default input device changes (AirPods, a headset, Zoom) at the moment the stream stops: CoreAudio
    deadlocks between the stopping thread and its own IO thread. The stuck stream can't be recovered in this process.
    """

    def __init__(self, audio: np.ndarray) -> None:
        super().__init__("microphone stopped responding while stopping the recording")
        self.audio = audio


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

    def stop(self, timeout: float | None = None) -> np.ndarray:
        """Stop recording and return the audio. Raises MicFrozen if CoreAudio doesn't let go within `timeout`.

        The stop runs on its own thread so a CoreAudio deadlock can't freeze the caller (the key handler on the main
        thread). A stuck stop thread is abandoned; the app restarts to get a working microphone back.
        """
        stream, self._stream = self._stream, None
        if stream is not None:
            stopper = threading.Thread(target=_stop_stream, args=(stream,), daemon=True, name="mic-stop")
            stopper.start()
            stopper.join(config.STOP_TIMEOUT_SECONDS if timeout is None else timeout)
            if stopper.is_alive():
                raise MicFrozen(self._audio())
        return self._audio()

    def _audio(self) -> np.ndarray:
        with self._lock:
            if not self._chunks:
                return np.zeros(0, dtype=np.float32)
            return np.concatenate(self._chunks).flatten()

    def _on_audio(self, indata, _frames, _time, _status) -> None:
        with self._lock:
            self._chunks.append(indata.copy())
        rms = float(np.sqrt(np.mean(indata**2)))
        self.level = min(1.0, rms * 12)


def _stop_stream(stream) -> None:
    stream.stop()
    stream.close()


def _reset_portaudio() -> None:
    """Restart PortAudio so it reads the current device list.

    Uses sounddevice internals (checked against 0.5.6). If a future version renames them, the retry fails and the app
    shows "Microphone unavailable", as it did before this fix.
    """
    sd._terminate()
    sd._initialize()
