#!/bin/bash
# Medyadan metne: programı başlatır ve tarayıcıda açar.
cd "$(dirname "$0")" || exit 1
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3 bulunamadı. Terminal'de 'python3' yazınca Mac kurulum önerirse kabul et,"
  echo "kurulum bitince bu dosyayı tekrar aç."
  read -r -p "Kapatmak için Enter'a bas..."
  exit 1
fi

python3 app.py
echo ""
read -r -p "Kapatmak için Enter'a bas..."
