#!/bin/sh
# Build a standalone sample without copying or loading the live local/ directory.
set -eu
cd "$(dirname "$0")/.."
mkdir -p output
demo=$(mktemp -d output/sample.XXXXXX)
skill=.agents/skills/assign-cleaning-duties
mkdir -p "$demo/$skill/scripts" "$demo/local/source"
cp duties.py "$demo/"
cp "$skill/scripts/duties.py" "$demo/$skill/scripts/"
cp samples/source/history-2026.md "$demo/local/source/"
cp samples/destination.json "$demo/local/"
(
    cd "$demo"
    uv run duties.py init local/source/history-2026.md
    uv run duties.py preview 2027-01 > /dev/null
    uv run duties.py preview 2027-05 > /dev/null
)
printf '仮名の名簿と当番表の保存先  %s/local/\n' "$demo"
