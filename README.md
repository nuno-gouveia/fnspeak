# fnspeak

Push-to-talk dictation for macOS that runs entirely on your Mac. Hold **Fn**, speak, let go, and the text is pasted where your cursor is. No account, no usage limits, and no audio leaves your machine.

<p align="center">
  <img src="docs/island-listening.png" alt="Island while listening: red dot and live mic level" height="64">
  <img src="docs/island-transcribing.png" alt="Island while transcribing" height="64">
  <img src="docs/island-pasted.png" alt="Island after the text is pasted" height="64">
</p>
<p align="center"><em>The status island at the bottom of the screen: listening, transcribing, pasted.</em></p>

- **Fast:** NVIDIA Parakeet TDT v3 through [parakeet-mlx](https://github.com/senstella/parakeet-mlx). About 0.25s for a short clip on an M4, and about 2s for a minute of audio. It detects the language itself (25 European languages, including English and Portuguese).
- **Nothing gets lost:** every transcription is saved to `history/dictation_history_YYYY-MM-DD.md` **before** it's pasted, so if a paste doesn't land, the text is still saved. When cleanup changed the text, the raw version is saved under it.
- **Shows its state:** a floating island at the bottom of the screen shows what it's doing: listening (red dot and mic level), transcribing, cleaning up, pasted, or an error.
- **Cleanup modes:** off, light (rules only, instant) or smart (a small local LLM).

## Requirements

- A Mac with Apple Silicon (M1 or later). MLX doesn't run on Intel Macs.
- [uv](https://docs.astral.sh/uv/) (setup step 1 installs it). It provides Python 3.12 or later, so you don't need Python installed already.
- About 2 GB of disk for the speech model, plus about 2 GB more if you use smart cleanup. Models download the first time they're used.

## Setup (about 5 minutes)

1. **Install [uv](https://docs.astral.sh/uv/)** if you don't have it. fnspeak uses it to install the right Python version and all the dependencies, so you don't need to set up Python yourself:
   ```bash
   curl -LsSf https://astral.sh/uv/install.sh | sh
   ```
2. **Clone the repo:**
   ```bash
   git clone https://github.com/nuno-gouveia/fnspeak.git
   cd fnspeak
   ```
3. **Stop Fn from opening the emoji picker:** System Settings > Keyboard > "Press 🌐 key to" > **Do Nothing**.
4. **Quit any other app that listens to Fn** (for example another dictation app), so the two don't compete for the key.
5. **Start it once from Terminal** so macOS asks for permissions:
   ```bash
   uv run python -m dictation.app
   ```
6. In System Settings > Privacy & Security, allow **Terminal** in:
   - **Microphone** (macOS asks the first time you hold Fn)
   - **Input Monitoring** (to see the Fn key)
   - **Accessibility** (to send Cmd+V)

   Then press Ctrl+C in Terminal and run the command again. macOS only applies new permissions after the app restarts.
7. Wait for 💤 to turn into 🎙 in the menu bar (a few seconds, longer on the first run while the model downloads), then hold Fn and talk.

## Daily use

- Double-click `start-dictation.command`. It starts the app in the background and closes its Terminal window. The log goes to `logs/dictation.log`.
- To start it at login: System Settings > General > Login Items > **+** > pick `start-dictation.command`.
- Menu bar icon: 🎙 ready · 🔴 listening · ⏳ transcribing · ⚠️ paste failed (the text is in history).
- Menu: **Cleanup: off / light / smart**, **Copy last transcription**, **Copy last raw transcription**, **Open today's history**, **Quit**.
- Taps shorter than 0.3s are ignored. Fn plus another key (Fn+F1, Fn+arrow) cancels the recording, so your normal shortcuts keep working.

## Cleanup modes

- **Light (default):** instant, rules only. Removes um, uh and hmm, plus repeated words ("the the", "I I want", "with the with the"). It never adds or rewords anything.
- **Smart:** a small local LLM (Qwen2.5 3B Instruct through MLX) that also removes false starts and fixes punctuation. It adds 2 to 5s per clip and downloads about 2 GB the first time you pick it. If it drops any meaningful word, the light result is pasted instead. Treat it as experimental. **See the license note below before using it commercially.**
- **Off:** pastes exactly what was heard.

## Speed

On a Mac that has been idle for a while, macOS pages models out of memory and slows down background apps, which can make the first dictation take 10 to 20 seconds. Three things prevent that: the model weights stay in memory, App Nap is turned off for the app, and pressing Fn starts warming the model while you're still speaking.

## Settings

Edit `dictation/config.py`, then restart the app.

- `WORD_FIXES`: words it keeps getting wrong, for example `"git hub": "GitHub"`. Put your own product names and jargon here.
- `ENGINE = "whisper"`: slower (2 to 4s) but accepts `VOCABULARY_PROMPT`, a list of words to spell correctly. Install it first with `uv sync --extra whisper`.
- `CLEANUP_MODE` (`"off"`, `"light"`, `"smart"`): the mode at startup. `CLEANUP_MODEL` picks the smart mode LLM.
- `SOUNDS`, `RESTORE_CLIPBOARD`, `MIN_HOLD_SECONDS`, `SILENCE_RMS`.

## Troubleshooting

- **Nothing happens when you press Fn:** Terminal doesn't have Input Monitoring permission, or another app is using Fn. Check `logs/dictation.log`.
- **Text appears in history but not at the cursor:** Terminal doesn't have Accessibility permission, or the app in front had no text field. Use **Copy last transcription**.
- **The emoji picker opens:** see step 3 of the setup.

## Privacy

Audio is recorded and transcribed only while you hold Fn, and all of it happens locally. The only network access is the one-time model download from Hugging Face. Your history and logs stay in `history/` and `logs/`, which are git-ignored.

## Models and their licenses

The models aren't included in this repo. They download from Hugging Face the first time they're used, and each one has its own license:

| Used for | Model | License |
| --- | --- | --- |
| Speech to text (default) | [nvidia/parakeet-tdt-0.6b-v3](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3), MLX build [mlx-community/parakeet-tdt-0.6b-v3](https://huggingface.co/mlx-community/parakeet-tdt-0.6b-v3) | CC-BY-4.0 |
| Speech to text (optional) | [openai/whisper-large-v3-turbo](https://huggingface.co/openai/whisper-large-v3-turbo), MLX build [mlx-community/whisper-large-v3-turbo](https://huggingface.co/mlx-community/whisper-large-v3-turbo) | MIT |
| Smart cleanup (optional) | [Qwen/Qwen2.5-3B-Instruct](https://huggingface.co/Qwen/Qwen2.5-3B-Instruct), MLX build [mlx-community/Qwen2.5-3B-Instruct-4bit](https://huggingface.co/mlx-community/Qwen2.5-3B-Instruct-4bit) | Qwen Research License (**no commercial use**) |

**Smart mode and commercial use:** the Qwen2.5 3B model is licensed for research and non-commercial use only. If you use this app for commercial work, keep cleanup on light or off, or set `CLEANUP_MODEL` to a model with a permissive license, such as `mlx-community/Qwen2.5-1.5B-Instruct-4bit` or `mlx-community/Qwen2.5-7B-Instruct-4bit` (both Apache 2.0). Check the license on each model's page yourself, since this table isn't legal advice.

The MIT license below covers the code in this repo only, not the models.

## License

[MIT](LICENSE)
