"""Speech-to-text, fully on-device (MLX on Apple Silicon).

Two engines:
- "parakeet" (default): NVIDIA Parakeet TDT v3. ~0.25s per clip, auto-detects 25 European languages incl. EN and PT.
- "whisper": OpenAI Whisper large-v3-turbo. ~2s per clip (~4s with auto language), supports a vocabulary prompt.
"""

import re

import numpy as np

from . import config

_model = None


def _load():
    global _model
    if _model is None:
        if config.ENGINE == "parakeet":
            from parakeet_mlx import from_pretrained

            _model = from_pretrained(config.PARAKEET_MODEL)
        else:
            from huggingface_hub import snapshot_download

            _model = snapshot_download(config.WHISPER_MODEL)  # local path, avoids a network check per clip
    return _model


def _run(audio: np.ndarray) -> str:
    model = _load()
    if config.ENGINE == "parakeet":
        import mlx.core as mx
        from parakeet_mlx.audio import get_logmel

        mel = get_logmel(mx.array(audio.astype(np.float32)), model.preprocessor_config)
        return model.generate(mel)[0].text

    import mlx_whisper

    result = mlx_whisper.transcribe(
        audio.astype(np.float32),
        path_or_hf_repo=model,
        language=config.LANGUAGE,
        initial_prompt=config.VOCABULARY_PROMPT,
        condition_on_previous_text=False,
    )
    return str(result.get("text", ""))


def _fix_words(text: str) -> str:
    for wrong, right in config.WORD_FIXES.items():
        text = re.sub(rf"\b{re.escape(wrong)}\b", right, text, flags=re.IGNORECASE)
    return text


def transcribe(audio: np.ndarray) -> str:
    if audio.size == 0 or float(np.sqrt(np.mean(audio**2))) < config.SILENCE_RMS:
        return ""
    return _fix_words(" ".join(_run(audio).split()))


def keep_in_memory() -> None:
    """Ask MLX to keep model weights wired in RAM, so macOS does not page them out while the app sits idle.

    Paged-out weights are why the first dictation after 10+ idle minutes used to take 12-20s instead of under 1s.
    """
    import mlx.core as mx

    try:
        info = mx.device_info() if hasattr(mx, "device_info") else mx.metal.device_info()
        limit = int(info["max_recommended_working_set_size"])
        mx.set_wired_limit(limit)
    except Exception as exc:  # noqa: BLE001 - older MLX or no Metal: the app still works, just colder after idle
        print(f"Could not set the MLX wired memory limit: {exc}")


def nudge() -> None:
    """Tiny run to pull the model back into memory. Called when the dictation key goes down, so it overlaps with speaking."""
    _run(np.zeros(config.SAMPLE_RATE // 2, dtype=np.float32))


def warm_up() -> None:
    """Download (first run), load, and run once, so the first real dictation is fast."""
    noise = (np.random.default_rng(0).standard_normal(config.SAMPLE_RATE * 2) * 0.05).astype(np.float32)
    _run(noise)
