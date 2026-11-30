# media-to-text

Local, browser-based audio and video to text. Drop in a recording or a video and get a transcript, plus an optional timeline of scene frames and on-screen text (OCR). Everything runs on your own machine using [OpenAI Whisper](https://github.com/openai/whisper); no files are uploaded anywhere.

The interface is available in **English** (default) and **Turkish**; switch with the EN / TR toggle at the top right. A Turkish guide is in [README.tr.md](README.tr.md). MIT licensed.

## Setup (once, macOS)

1. Put the folder somewhere convenient, e.g. `~/Desktop/media-to-text`.
2. Open Terminal and run:
   ```
   cd ~/Desktop/media-to-text && chmod +x start.command && xattr -dr com.apple.quarantine .
   ```
3. Double-click `start.command`. The app opens in your browser. (If macOS says it can't be verified: right-click the file, then Open.)
4. In **Requirements**, click **Install missing** and wait.
   - If Homebrew is missing, the page shows the single command to paste into Terminal.
   - Whisper downloads about 1-2 GB and takes a few minutes.
   - Tesseract (optional) is installed too; it is only used to read on-screen text in videos.

## Usage

1. Double-click `start.command`.
2. Drag an audio or video file into the box, or click to choose one. A waveform appears once it is uploaded.
3. Pick the quality and the spoken language, then click **Transcribe**.
4. When it finishes, copy the text or download `.txt` / `.srt`. Outputs are also kept in the `outputs` folder.
   **Copy summary prompt** puts a ready-made prompt plus the transcript on the clipboard, so you can paste it into Claude for a summary and task list.
5. When you are done, click **Quit the program** at the bottom of the page.

If you add a video, an **Also analyze the video** option appears. When enabled, a `<name>.visual.md` timeline is written: for every scene, the frame, the text on screen, and what was said at that time. Frames are saved in `outputs/<name>/frames/`.

The first run downloads the chosen model once (small ~0.5 GB, medium ~1.5 GB, turbo ~1.6 GB, large ~3 GB).

## Notes

- **Speed:** On a Mac, Whisper runs on the CPU. A 1-hour recording takes roughly 20-60 minutes with medium and several hours with large. Don't let the Mac sleep or close the Terminal window (the app tries to prevent sleep itself).
- **Junk lines:** On silent or unclear parts Whisper can invent lines such as "Altyazı M.K." or repeat a word. **Remove repeated lines** deletes them; the uncleaned text is kept as `.raw.txt`. If most of a recording is silent, the page warns you.
- **Troubleshooting:** Check the Terminal window and the "Technical details" section on the page.

## Layout

- `app.py` - the program (Python standard library only)
- `web/index.html` - the interface (single file, no build step; EN/TR strings live in its `I18N` object)
- `start.command` - double-click launcher for macOS
- `dev/` - a fake Whisper for testing without torch
- `.venv/` - the Whisper environment, created by setup
- `outputs/` - transcripts (and `frames/` for videos); `uploads/` - temporary uploads

## Roadmap

- **Phase 1 (done):** requirements check and one-click install, upload, transcription, waveform, cleanup, `.txt` / `.srt`, history.
- **Phase 2a (done):** "Copy summary prompt" button.
- **Phase 2b (planned):** in-app summary and task extraction; the engine (Claude API or a local model) is not decided yet.
- **Phase 3a (done):** video support: scene frames, on-screen text (OCR) and a speech timeline.
- **Phase 3b (planned, optional):** describe the frames with a vision model (local model or API).

## Privacy

The contents of `outputs/` and `uploads/` are excluded by `.gitignore`; your transcripts and recordings are never pushed to GitHub.

## License

MIT. See `LICENSE`.
