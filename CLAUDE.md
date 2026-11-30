# media-to-text

Local, browser-based audio/video → text app built on OpenAI Whisper. A tiny Python server (stdlib only)
serves a single-page UI; Whisper runs from a private `.venv`. Nothing is uploaded anywhere.
Owner: Oğuz (Turkish speaker). Talk to him in Turkish; keep code, comments, identifiers, folder/file names and commit messages in English.
The project language is English. The UI ships in English (default) and Turkish (`README.tr.md` is the Turkish guide).

## Layout
- `app.py` – whole backend. No third-party deps, must stay Python 3.8 compatible (macOS system python is 3.9).
- `web/index.html` – whole frontend (inline CSS/JS, no build step, no external fonts/CDNs). `__TOKEN__` is replaced at startup.
- `start.command` – double-click launcher for macOS (runs `python3 app.py`).
- `dev/` – fake Whisper for testing without torch (see Testing).
- Runtime dirs, gitignored contents: `.venv/`, `uploads/` (uploads, deleted after success), `outputs/` (outputs per recording).

## Run
`python3 app.py` → http://localhost:8765 (next free port up to +19). `NO_BROWSER=1` skips opening the browser.
A second launch detects the running instance via `/api/ping` and just opens the browser.

## How it works
- **Requirements** (`check_requirements`): Python ≥3.8, ffmpeg+ffprobe, Homebrew (only needed if ffmpeg missing), `.venv`, `openai-whisper`
  in the venv. `do_install` runs `brew install ffmpeg` → `python3 -m venv .venv` → `pip install --upgrade pip openai-whisper` in a thread,
  streaming a log. Homebrew itself cannot be auto-installed (needs sudo/interaction); the UI shows the official command instead.
- **Upload**: raw body `POST /api/upload?name=` streamed to `uploads/<id>/<name>`, validated with ffprobe, then a thread computes the waveform.
- **Waveform**: ffmpeg `astats` RMS per 100 ms → 140 bars; also reports the silent fraction (UI warns at ≥10%).
- **Job** (`run_job`): one at a time. Runs `.venv/bin/python -u -m whisper <file> --model M --language L --output_dir outputs/<name>
  --output_format all --verbose True --fp16 False --condition_on_previous_text False --no_speech_threshold 0.6 --task transcribe`.
  stdout/stderr are split on `\r` and `\n`; `[mm:ss.mmm --> mm:ss.mmm] text` lines drive progress (`SEG_RE`), tqdm lines drive
  the one-time model-download percentage (`DL_RE`). `caffeinate` keeps macOS awake. Cancel = terminate the process.
- **Visual analysis** (`run_visual`, optional checkbox, only when ffprobe finds a real video stream): after Whisper, ffmpeg
  `select='eq(n,0)+gt(scene,SCENE_THRESHOLD)'` extracts up to `MAX_FRAMES` keyframes to `outputs/<name>/frames/`, tesseract (`tur+eng`,
  optional dependency, installed by the optional brew step) OCRs each (frame upscaled 2x, tesseract TSV rebuilt into layout: words split into cells at wide gaps, cells sharing a left edge form columns, columns aligned on ≥3 rows become a markdown table, other columns become text panels ordered left-first then top-down, stray labels last; near-duplicate text collapsed), and `<name>.visual.md` merges scenes with
  the `.srt` segments (cleanup rules applied). Failures never fail the transcript; a `visual_note` is shown. Cancel works during analysis.
- **Cleanup** (`clean_transcript`, optional checkbox): removes "Altyazı M.K." style lines and collapses runs of ≥4 identical lines.
  When it changes anything the raw text is kept as `<name>.raw.txt`. `.srt` is never cleaned. json/tsv/vtt are deleted.
- **API**: GET `/api/{ping,check,install,job,history,wave,result}`, `/download/<folder>/<file>`;
  POST `/api/{install,upload,discard,start,cancel,clear,reveal,quit}`.

## Security rules (keep)
Bind 127.0.0.1 only; reject Host headers other than localhost/127.0.0.1; every POST needs the per-start `X-Token`;
download/result paths go through `safe_out_path` (no traversal). Never log or store transcript content outside `outputs/`.

## Conventions
- UI languages: English (default) and Turkish, switched with the EN/TR toggle (top right, choice kept in localStorage). All UI strings live in the `I18N` object in `web/index.html`; backend messages in `MSG` in `app.py` (rendered per request via the `X-Lang` header; stored job/install state holds `M(key, ...)` objects, never pre-translated text). Add every new string to both languages. Sentence case, plain wording. Visual identity: cobalt accent, serif (Iowan Old Style/Palatino) for headings and
  transcript text, sans for UI, the waveform doubles as the progress bar. Light and dark mode via CSS variables. Keep it dependency-free.
- User data (transcripts, uploads) must never be committed; `.gitignore` covers `outputs/*` and `uploads/*`.
- Don't claim "files never leave this computer" in the UI for any feature that calls an external API (see Phase 2).

## Testing
No test suite yet. Real Whisper needs torch and multi-GB models, so use the fake:
1. `bash dev/setup_fake_whisper.sh` creates `.venv` with a fake `openai-whisper` that prints Whisper-style segment lines, writes
   txt/srt/json/tsv/vtt, simulates a model download, and fails when `--language Arabic` is chosen (error path).
   `STUB_SLOW=1.2` slows segments for progress/cancel tests.
2. Start `NO_BROWSER=1 python3 app.py`, drive the API or use Playwright against http://localhost:8765.
3. Delete `.venv` afterwards so the real install flow runs again.
The real-Whisper path on macOS (Apple Silicon, CPU only) was only exercised by the owner by hand.

## Roadmap
- **Phase 1 (done):** requirements check + one-click install, upload, transcription, waveform, cleanup, txt/srt, history.
- **Phase 3a (done):** video support + scene frames + OCR timeline. **Phase 3b (later, optional):** caption keyframes with a vision
  model; local (Ollama VLM) keeps the privacy promise, an API does not (ask the owner, update the privacy copy).
- **Phase 2 (in progress): summary + action items from the transcript.**
  1. (DONE) "Copy prompt" button on the result (`SUMMARY_PROMPT` in `web/index.html`): copies a ready prompt (summary, decisions, tasks with owner/what/due date, fix obvious
     transcription errors from context) plus the transcript for pasting into Claude. No setup, no network.
  2. In-app generation, engine NOT decided yet (owner chose to start with the copy button): either Claude API
     (best quality, API key stored outside the repo and gitignored, transcript leaves the machine, update the privacy copy) or a local
     model via Ollama (private, ~5–10 GB, weaker Turkish, long transcripts need chunking). Ask the owner before picking.
  3. Save results next to the transcript (e.g. `<name>.ozet.md`) and show them in the result view and history.
