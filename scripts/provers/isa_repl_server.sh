#!/usr/bin/env bash
# Start an IsaREPL server for the `isabelle` prover backend.
#
# This replaces upstream's repl_server.sh for two reasons, both documented in
# handoff.md:
#
#   1. upstream's bootstrap calls Thy_Info.register_thy, which only exists in
#      the author's patched Isabelle. Stock Isabelle2025-2 does not have it.
#      Theory registration is not needed to prove a single obligation, and
#      NTP4VC's own tooling disables it with set_register_thy(False).
#   2. the server reads ML_MAX_HEAP (in GB) and needs a REPL_PID that outlives
#      the build, neither of which upstream's script sets on this platform.
set -euo pipefail

ADDRESS="${1:-127.0.0.1:6666}"
BASE_SESSION="${2:-HOL}"
OUTPUT_DIR="${3:-${TMPDIR:-/tmp}/lemmanet-isarepl}"
THREADS="${ISA_REPL_THREADS:-2}"
MAX_HEAP="${ML_MAX_HEAP:-2}"

usage() {
    cat <<EOF
Usage: $0 [ADDRESS] [BASE_SESSION] [OUTPUT_DIR]

  ADDRESS       host:port to listen on (default 127.0.0.1:6666)
  BASE_SESSION  built Isabelle session to load (default HOL; use NTP4Verif for
                NTP4VC obligations)
  OUTPUT_DIR    where evaluated theories write their artefacts

Environment:
  ISA_REPL_THREADS  Isabelle worker threads (default 2)
  ML_MAX_HEAP       Poly/ML heap ceiling in GB, read by the server (default 2)

Requires the Isa_REPL session; build it with scripts/provers/setup_isa_repl.sh.
EOF
}

[[ "${1:-}" == "-h" || "${1:-}" == "--help" ]] && { usage; exit 0; }

command -v isabelle >/dev/null || { echo "isabelle is not on PATH" >&2; exit 1; }

mkdir -p "$OUTPUT_DIR"
BOOTSTRAP="$(mktemp -d)"
trap 'rm -rf "$BOOTSTRAP"' EXIT

cat > "$BOOTSTRAP/LemmaNetREPL.thy" <<EOF
theory LemmaNetREPL
imports "Isa_REPL.Isa_REPL"
begin
ML \\<open>
REPL.disable_output () ;
Isabelle_Thread.join (REPL_Server.startup (Path.explode "$OUTPUT_DIR") NONE "$ADDRESS");
error "IGNORE THIS ERROR"
\\<close>
end
EOF

cat > "$BOOTSTRAP/ROOT" <<EOF
session LemmaNetREPL = "$BASE_SESSION" +
 sessions Isa_REPL Auto_Sledgehammer
 theories LemmaNetREPL
EOF

echo "Starting the IsaREPL server on $ADDRESS with base session $BASE_SESSION" >&2

# REPL_PID must outlive the build: the server's watchdog exits when that
# process disappears, so it is this script rather than a transient subshell.
REPL_DEFAULT_SESSION="$BASE_SESSION" \
REPL_PID=$$ \
ML_MAX_HEAP="$MAX_HEAP" \
    isabelle build -o quick_and_dirty=true -o "threads=$THREADS" \
        -D "$BOOTSTRAP" LemmaNetREPL
