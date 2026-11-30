#!/bin/bash
# media-to-text: starts the program and opens it in the browser.
cd "$(dirname "$0")" || exit 1
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3 was not found. If macOS offers to install it when you type 'python3' in Terminal,"
  echo "accept, and open this file again when the installation finishes."
  read -r -p "Press Enter to close..."
  exit 1
fi

python3 app.py
echo ""
read -r -p "Press Enter to close..."
