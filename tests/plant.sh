#!/bin/sh
# Plants bugs in src/lib.rt, one at a time, and checks that the tests or the
# build's proofs notice each. The source is put back at the end. Takes about
# half a minute a bug. Run it on a build box, in one job:
#     burst run -- sh tests/plant.sh
set -eu
cd "$(dirname "$0")/.."
cp src/lib.rt /tmp/plant-lib.rt.$$
trap 'cp /tmp/plant-lib.rt.$$ src/lib.rt; rm -f /tmp/plant-lib.rt.$$' EXIT
trap 'exit 1' INT TERM
python3 tests/plant.py
