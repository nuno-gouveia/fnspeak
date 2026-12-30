# fnspeak

Push-to-talk dictation for macOS that runs entirely on your Mac. Hold **Fn** (or another key you choose), speak, let go, and the text is pasted where your cursor is. No account, no usage limits, and no audio leaves your machine.

<p align="center">
  <img src="docs/island-listening.png" alt="Island while listening: red dot and live mic level" height="64">
  <img src="docs/island-transcribing.png" alt="Island while transcribing" height="64">
  <img src="docs/island-pasted.png" alt="Island after the text is pasted" height="64">
</p>
<p align="center"><em>The status island at the bottom of the screen: listening, transcribing, pasted.</em></p>

- **Fast:** NVIDIA Parakeet TDT v3 through [parakeet-mlx](https://github.com/senstella/parakeet-mlx). About 0.25s for a short clip on an M4, and about 2s for a minute of audio. It detects the language itself (25 European languages, including English and Portuguese).
- **Nothing gets lost:** every transcription is saved to `history/dictation_history_YYYY-MM-DD.md` **before** it's pasted, so if a paste doesn't land, the text is still saved. When cleanup changed the text, the raw version is saved under it.
- **Shows its state:** a floating island at the bottom of the screen shows what it's doing: listening (red dot and mic level), transcribing, cleaning up, pasted, or an error.
- **Cleanup modes:** off, light (rules only, instant) or smart (a small local LLM, an optional install).

## Requirements

- A Mac with Apple Silicon (M1 or later). MLX doesn't run on Intel Macs.
- [uv](https://docs.astral.sh/uv/) (setup step 1 installs it). It provides Python 3.12 or later, so you don't need Python installed already.
- Apple's command line tools, to compile the app (setup step 1 checks for them). You already have them if you use Xcode or Homebrew.
- About 2 GB of disk for the speech model, plus about 2 GB more if you use smart cleanup. Models download the first time they're used.

## Setup (about 5 minutes)

You need Terminal only for these setup steps. After that, fnspeak is a normal Mac app: you open it from Spotlight and it lives in the menu bar.

1. **Install the tools** if you don't have them. [uv](https://docs.astral.sh/uv/) installs the right Python version and all the dependencies, so you don't need to set up Python yourself. The command line tools compile the app; if macOS says they're already installed, move on.
   ```bash
   curl -LsSf https://astral.sh/uv/install.sh | sh
   ```
   ```bash
   xcode-select --install
   ```
2. **Clone the repo:**
   ```bash
   git clone https://github.com/nuno-gouveia/fnspeak.git
   cd fnspeak
   ```
3. **Stop Fn from opening the emoji picker:** System Settings > Keyboard > "Press 🌐 key to" > **Do Nothing**. You can skip this if you'll use another dictation key (see [Choosing the dictation key](#choosing-the-dictation-key)).
4. **Quit any other app that listens to Fn** (for example another dictation app), so the two don't compete for the key.
5. **Build the app.** This installs the dependencies and puts `fnspeak.app` in `~/Applications`, then starts it:
   ```bash
   ./scripts/build-app.sh
   ```
6. **Allow fnspeak** when macOS asks, or in System Settings > Privacy & Security:
   - **Input Monitoring** (to see the Fn key). fnspeak waits for this one and starts by itself once you allow it.
   - **System & App Protection Override** (to paste). Before macOS 27.3 this is **Device Control and Data Access** (macOS 27) or **Accessibility** (macOS 26 and earlier), and you only turn it on. See [Pasting on macOS 27.3 and later](#pasting-on-macos-273-and-later).
   - **Microphone**
   - **Files in your Documents folder** (or Desktop or Downloads), if the repo is in one of them. The app runs the code from the repo.

   If fnspeak is already in a list but Fn does nothing, select it, remove it with **−**, and add it again with **+** from `~/Applications`. That's the Applications folder inside your home folder, not the main one: in the file window, press **⌘⇧G** and enter `~/Applications/fnspeak.app`.

   fnspeak has no window, and no menu bar icon until it can start. If you open it and nothing happens, it's waiting for Input Monitoring.
7. Wait for 💤 to turn into 🎙 in the menu bar (a few seconds, longer on the first run while the model downloads), then hold Fn and talk.
8. **Start it at login** (optional): System Settings > General > Login Items > **+** > pick `fnspeak` in `~/Applications`.

## Pasting on macOS 27.3 and later

When you add fnspeak to System Settings > Privacy & Security > **System & App Protection Override**, macOS asks how much it can control. You don't need to give it your whole Mac:

1. Click **Choose Apps**, not "Override System Protections".
2. Add each app you dictate into.
3. Set each one to **At Any Time**. New apps start as **Ask First**, which makes macOS ask again every day.

With **Choose Apps**, macOS doesn't let fnspeak press Cmd+V, so it uses the Paste command in the app's own menu instead. In an app you didn't choose, or one without a Paste command, the island says **Press ⌘V to paste** and the text stays on your clipboard.

To add an app later, click **ⓘ** next to fnspeak in the same list.

## Upgrading from the Terminal version

Earlier versions ran from Terminal, so the permissions belonged to Terminal. To move to the app:

1. Remove `start-dictation.command` from System Settings > General > Login Items, if you added it there.
2. Run `git pull`, then follow setup steps 5 to 8. The build stops the copy that runs from Terminal, so the two don't compete for Fn.
3. Remove Terminal from Input Monitoring, Microphone and System & App Protection Override (Accessibility on older macOS), unless something else you use needs it there.

## Daily use

- Open **fnspeak** from Spotlight, Launchpad or `~/Applications`. The log goes to `logs/dictation.log`.
- **If it jams, open fnspeak again.** Opening it while it's running restarts the dictation, even when the menu bar icon doesn't respond. **Restart** in the menu does the same when the menu works.
- Menu bar icon: 🎙 ready · 🔴 listening · ⏳ transcribing · ⚠️ not pasted (the text is on your clipboard and in history).
- Menu: **Settings** (dictation key and cleanup mode), **Copy last transcription**, **Copy last raw transcription**, **Open today's history**, **Restart**, **Quit**.
- Taps shorter than 0.3s are ignored. The dictation key plus another key (Fn+F1, Fn+arrow, Right Command+C) cancels the recording, so your normal shortcuts keep working.

## Updating

```bash
git pull
./scripts/build-app.sh
```

The script updates the dependencies and restarts fnspeak. It only rebuilds the app when the launcher or the icon changed, or after an update to the command line tools, so most updates keep your permissions. When it does rebuild, macOS asks for them again (see setup step 6).

## Choosing the dictation key

Fn is the default. To use another key, open the menu and go to **Settings > Dictation key**:

- **Fn / 🌐**
- **Right Option**
- **Right Command**
- **Right Control** (external keyboards; MacBooks don't have one)
- **Right Shift**

The new key works right away and is remembered after a restart. Only the right-hand key counts, so the left one keeps working as normal. fnspeak can't block the key from reaching other apps, which is why only keys that do nothing when held on their own are offered.

## Cleanup modes

Pick the mode from the menu, under **Settings > Cleanup**. Your choice is remembered after a restart.

- **Light (default):** instant, rules only. Removes um, uh and hmm, plus repeated words ("the the", "I I want", "with the with the"). It never adds or rewords anything.
- **Smart:** a small local LLM (Qwen2.5 3B Instruct through MLX) that also removes false starts and fixes punctuation. It's an optional install, because it needs 11 more Python packages. Install it once with `./scripts/build-app.sh --smart`, and later updates keep it. It adds 2 to 5s per clip and downloads about 2 GB the first time you pick it. If it drops any meaningful word, the light result is pasted instead. Treat it as experimental. **See the license note below before using it commercially.**
- **Off:** pastes exactly what was heard.

## Dependencies

fnspeak installs 40 Python packages on a Mac by default, and 51 with smart mode. All of them come from PyPI, and `uv.lock` pins every version with a SHA-256 hash, which uv checks on install. To remove smart mode, run `uv sync` in the fnspeak folder (it removes optional parts you don't name), then `./scripts/build-app.sh`.

## Speed

On a Mac that has been idle for a while, macOS pages models out of memory and slows down background apps, which can make the first dictation take 10 to 20 seconds. Three things prevent that: the model weights stay in memory, App Nap is turned off for the app, and pressing the dictation key starts warming the model while you're still speaking.

## Settings

Edit `dictation/config.py`, then restart the app (open fnspeak again, or **Restart** in the menu).

- `WORD_FIXES`: words it keeps getting wrong, for example `"git hub": "GitHub"`. Put your own product names and jargon here.
- `ENGINE = "whisper"`: slower (2 to 4s) but accepts `VOCABULARY_PROMPT`, a list of words to spell correctly. Install it first with `./scripts/build-app.sh --whisper`. Later updates keep it.
- `HOTKEY` and `CLEANUP_MODE`: the dictation key and cleanup mode to start with. Once you pick them from the menu, your choices are saved to `settings.json` and override these. Delete `settings.json` to go back to the values in `config.py`. `CLEANUP_MODEL` picks the smart mode LLM. If smart mode is chosen but not installed, fnspeak starts in light mode and says so in the log.
- `SOUNDS`, `RESTORE_CLIPBOARD`, `MIN_HOLD_SECONDS`, `SILENCE_RMS`.

## Troubleshooting

- **No 🎙 in the menu bar:** fnspeak is waiting for Input Monitoring, or something failed at startup. Check `logs/dictation.log`. Lines that start with `[fnspeak.app]` come from the app itself.
- **Nothing happens when you press the dictation key:** fnspeak doesn't have Input Monitoring permission, or another app is using the same key. Check `logs/dictation.log`, then open fnspeak again to restart it.
- **Text appears in history but not at the cursor:** fnspeak doesn't have permission to paste into that app, or the app in front had no text field. Use **Copy last transcription**, and see [Pasting on macOS 27.3 and later](#pasting-on-macos-273-and-later).
- **"Press ⌘V to paste" on the island:** macOS didn't let fnspeak paste into that app. Press ⌘V, then add the app to fnspeak's list as above. `logs/dictation.log` says which app it was.
- **macOS asks to "temporarily control" an app:** the app is set to **Ask First**. Change it to **At Any Time**.
- **"Mic froze" on the island:** the microphone hung while stopping, usually because the input device changed as you released the key (AirPods, a headset, Zoom). fnspeak transcribes what it heard before the hang, or tells you the recording was lost, and restarts itself. Dictate again once 🎙 is back.
- **The emoji picker opens:** see step 3 of the setup.
- **macOS asks for the permissions again after an update:** the app was rebuilt, and macOS ties permissions to the exact build. See setup step 6.
- **Running without the app** (for development): `uv run python -m dictation.app` in Terminal, or double-click `start-dictation.command` to run it in the background. The permissions then belong to Terminal, not fnspeak. Quit fnspeak first, so the two don't compete for Fn.
- **Running the tests** (for development): `uv run pytest`.

## Uninstall

Quit fnspeak from its menu, delete `~/Applications/fnspeak.app`, and remove fnspeak from Login Items and from the lists in System Settings > Privacy & Security. Your history stays in the repo's `history/` folder until you delete the repo.

## Privacy

Audio is recorded and transcribed only while you hold the dictation key, and all of it happens locally. The only network access is the one-time model download from Hugging Face. Your history and logs stay in `history/` and `logs/`, which are git-ignored.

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
