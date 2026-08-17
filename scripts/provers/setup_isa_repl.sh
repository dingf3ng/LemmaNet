#!/usr/bin/env bash
# Install the IsaREPL client and build the Isabelle components it needs.
#
# Commits are pinned in scripts/provers/PINS.toml. Run this inside the
# development container, with Isabelle on PATH.
#
# KNOWN LIMITATION: upstream IsaREPL hard-depends on a patched Isabelle that
# exports Thy_Info.register_thy (see the author's isabelle-packaging-ci
# PACKAGING_DESIGN.md). Stock Isabelle2025-2 does not export it, so
# scripts/provers/isa_repl_server.sh substitutes a bootstrap that skips theory
# registration. See handoff.md for the current status.
set -euo pipefail

PREFIX="${LEMMANET_PROVER_PREFIX:-$HOME/.lemmanet/provers}"
ISABELLE_BRANCH="Isabelle2025-2"

# repository:commit. Performant_Isabelle_ML is taken from main rather than the
# Isabelle2025-2 branch: only main writes the golden-ratio hash constants
# through Word.fromLarge, and the branch version raises Overflow on Isabelle's
# default 31-bit-word Poly/ML platform.
COMPONENTS=(
    "Performant_Isabelle_ML:91e90a002d6d33258bd5db81805b084d69485b49"
    "Isabelle_RPC:db6421ee32ae75423f9455bcf8d017d16a8a871f"
    "auto_sledgehammer:c9e2d04271771ba3fb096ded2e34f960815dd2ae"
    "Isa-REPL:51517e85fe84d3360f812072c4c16dcdbb7abea3"
)

usage() {
    cat <<EOF
Usage: $0 [--prefix DIR] [--skip-build]

  --prefix DIR   Install under DIR (default: \$LEMMANET_PROVER_PREFIX or
                 \$HOME/.lemmanet/provers)
  --skip-build   Register components without building the Isa_REPL session
EOF
}

SKIP_BUILD=0
while [[ $# -gt 0 ]]; do
    case "$1" in
        --prefix) PREFIX="$2"; shift 2 ;;
        --skip-build) SKIP_BUILD=1; shift ;;
        -h|--help) usage; exit 0 ;;
        *) echo "unknown argument: $1" >&2; usage >&2; exit 2 ;;
    esac
done

command -v isabelle >/dev/null || { echo "isabelle is not on PATH" >&2; exit 1; }
command -v pip >/dev/null || { echo "pip is not on PATH" >&2; exit 1; }

mkdir -p "$PREFIX"

for entry in "${COMPONENTS[@]}"; do
    name="${entry%%:*}"
    commit="${entry##*:}"
    target="$PREFIX/$name"
    if [[ ! -d "$target/.git" ]]; then
        git clone --quiet --branch "$ISABELLE_BRANCH" \
            "https://github.com/xqyww123/$name.git" "$target"
    fi
    git -C "$target" fetch --quiet origin
    git -C "$target" checkout --quiet "$commit"
    isabelle components -u "$target"
done

git -C "$PREFIX/Isa-REPL" submodule update --init --recursive >/dev/null

# The Python client must come from the pinned checkout: PyPI's IsaREPL 0.14.1
# is the older synchronous client and does not match this server. Both
# packages under-declare their runtime dependencies.
pip install --quiet --no-deps "$PREFIX/Isabelle_RPC" "$PREFIX/Isa-REPL"
pip install --quiet msgpack watchdog lmdb platformdirs xxhash

python3 -c "from IsaREPL import Client" || {
    echo "the IsaREPL client does not import" >&2; exit 1
}

if [[ "$SKIP_BUILD" == 0 ]]; then
    isabelle build -b -j 1 -o threads=4 Isa_REPL
fi

cat >&2 <<EOF

Components registered and Isa_REPL built under $PREFIX.

On a machine with little free memory, Isabelle's stock 4 GB JVM heap gets the
server OOM-killed at startup. Cap it in \$ISABELLE_HOME_USER/etc/settings:

  ISABELLE_TOOL_JAVA_OPTIONS="-Djava.awt.headless=true -Xms256m -Xmx1200m -Xss16m"
  ML_OPTIONS32="--minheap 200 --maxheap 1400"

Start a server with scripts/provers/isa_repl_server.sh.
EOF
