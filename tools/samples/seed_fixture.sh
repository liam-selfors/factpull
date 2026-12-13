#!/bin/sh
# seed_fixture.sh: copy the recorded extraction of the conversation samples
# into a workspace's LLM cache, so its first build replays the same facts.
# HAND-AUTHORED SAMPLE TOOL, not a spec-driven component.
# See examples/fixtures/README.md.
#
# Usage: tools/samples/seed_fixture.sh WORKSPACE
set -eu

if [ "$#" -ne 1 ]; then
    echo "usage: $0 WORKSPACE" >&2
    exit 2
fi

repo=$(cd "$(dirname "$0")/../.." && pwd)
src="$repo/examples/fixtures/llm-cache"
dest="$1/.factpull/llm"

if [ ! -d "$src" ]; then
    echo "$0: no fixture at $src" >&2
    exit 1
fi
if [ ! -d "$1" ]; then
    echo "$0: no workspace at $1" >&2
    exit 1
fi

mkdir -p "$dest"
cp -R "$src/." "$dest/"
echo "Seeded $(find "$src" -type f -name '*.json' | wc -l | tr -d ' ') cached replies into $dest"
