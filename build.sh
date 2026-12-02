#!/usr/bin/env bash
# Builds function.zip (code + pg8000). pg8000 is pure Python, so the package runs on Lambda
# (Linux) even if it is built on another system. The zip and build/ are not stored in git.
set -euo pipefail
cd "$(dirname "$0")"
rm -rf build function.zip
python3 -m pip install --quiet --target build -r requirements.txt
cp lambda_function.py build/
(cd build && zip -q -r ../function.zip .)
echo "function.zip: $(du -h function.zip | cut -f1)"
