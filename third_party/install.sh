#!/usr/bin/env sh
# Fetch the projects combined into Atlas into third_party/src/. Arguments are passed on; see install.py --help.
set -e
cd "$(dirname "$0")/.."
exec python3 third_party/install.py "$@"
