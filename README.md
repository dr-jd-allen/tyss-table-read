# YTSS Full-Cast Table-Read Studio

Local-first full-cast audiobook script adapter, multi-engine voice director, and BandLab / Audacity stem assembler built for ***The Year of Three Ships Sailing* — Book One: *The Absolved***.

## Quickstart on `spinwheel-pc` (Windows)

1. Ensure **Python 3.12+**, **Node.js 22+**, and **FFmpeg** (`winget install Gyan.FFmpeg`) are installed.
2. Clone and double-click **`start-windows.bat`** (or run from PowerShell/cmd):
   ```powershell
   git clone https://github.com/dr-jd-allen/tyss-table-read.git
   cd tyss-table-read
   .\start-windows.bat
   ```
3. On first launch:
   - `.env` is created automatically pointing `VAULT_PATH` to `C:\neuroprint\obsidian-tyss` and `MEDIA_PATH` to `C:\neuroprint\tyss-media` (strictly outside Obsidian Sync per `CLAUDE.md` Rule 10c).
   - Built-in **24 kHz Local Neural TTS (`Kokoro-ONNX v1.0`)** automatically downloads its model weights (`~115 MB`) into `C:\neuroprint\tyss-media\models\` so full-cast British/fantasy neural voices work immediately out of the box with zero API keys.
   - Add your `GEMINI_API_KEY`, `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, or local Chatterbox/F5-TTS/Ollama URLs either in `.env` or inside the studio's **Settings** dialog.

## Workflow Highlights

- **Vault-Safe Boundary:** Reads canonical prose (`05_Scenes/Novel - The Absolved/`) & character sheets (`02_Characters/`), writes adapted scripts to `05_Scenes/Audiobook scripts - The Absolved/`, logs stem exports to `07_References/Media Registry.md`, and stores 100% of `.wav`/`.mp3` caches, reference clips, and stem bundles in `C:\neuroprint\tyss-media`.
- **Stage 1 — Ear-First Prose-to-Script Conversion:** Adapts narrative prose into table-read scripts using Claude, Gemini 4, OpenAI, Local Ollama/LM Studio, or the built-in deterministic YTSS Ear-First Engine — trimming bare `"Skye said"` tags, routing `[internal]` POV thoughts and `[telepathic]` lines to dedicated FX buses, and detecting flashback variants (`SKYE (AGE 16)`, `SKYE (CHILD)`, `WYLL (AGE 10)`).
- **Hybrid Cast Studio & 4-Way Voice Shootout:** Mix and match **Local Kokoro-ONNX** (including 2-voice vector blends like `bf_lily+af_river`), **Gemini 3.8 Flash TTS + Voice Design**, **OpenAI `gpt-4o-mini-tts`**, **Local GPU Reference-WAV Cloning** (drop any 10–25s clip to auto-convert to `24 kHz mono 16-bit WAV` in `MEDIA_PATH\voices\`), and **ElevenLabs API**.
- **Non-Destructive Forgotten Realms & OC Pronunciation Lexicon:** Pre-seeded with *Faerûn*, *Chionthar*, *Scornubel*, *zalantar*, *Lae'zel*, *crèche K'liir*, *Vlaakith*, *k'chakhi*, *Szass Tam*, *illithid*, *ceremorphosis*, *sannish*, *Marpenoth*, plus editable OC entries (*Eleah Lovari*, *Amakiir*, *Rhys*, *Reyn*, *Accretus*) with 1-click word auditioning.
- **BandLab + Audacity Stem Package:** Exports `-18.0 LUFS` loudness-matched, silence-trimmed `00:00.000` WAV stems capped `<= 15` tracks for BandLab (including dedicated `FX_INTERNAL.wav` and `FX_TELEPATHY.wav` reverb/echo tracks), alongside Audacity `.lof` (individual movable clip timestamps) and `.labels.txt` cue tracks.
