#!/bin/bash
# Creates .venv with a FAKE "openai-whisper" so the UI/API can be tested without torch or model downloads.
set -e
cd "$(dirname "$0")/.."
python3 -m venv .venv
SP=$(.venv/bin/python -c "import site;print(site.getsitepackages()[0])")
mkdir -p "$SP/whisper" "$SP/openai_whisper-0.0.0.dist-info"
printf 'Metadata-Version: 2.1\nName: openai-whisper\nVersion: 0.0.0\n' > "$SP/openai_whisper-0.0.0.dist-info/METADATA"
cp dev/fake_whisper/whisper/*.py "$SP/whisper/"
echo "Fake Whisper installed in .venv. Delete .venv to go back to the real install flow."
