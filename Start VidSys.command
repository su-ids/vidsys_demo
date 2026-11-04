#!/bin/bash
# macOS: double-click to set up (first time) and open VidSys in your browser.
cd "$(dirname "$0")" || exit 1
export PATH="/Library/Frameworks/Python.framework/Versions/Current/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
for py in python3.13 python3.12 python3.11 python3.10 python3; do
  if command -v "$py" >/dev/null 2>&1; then
    "$py" scripts/launcher.py
    status=$?
    [ $status -ne 0 ] && read -r -p "Press Enter to close this window..."
    exit $status
  fi
done
osascript -e 'display dialog "VidSys needs Python 3.13. Click OK to open the download page, install it, then double-click Start VidSys again." with title "VidSys" buttons {"OK"}' >/dev/null
open "https://www.python.org/downloads/release/python-31311/"
