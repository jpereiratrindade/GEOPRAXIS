#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
DSM="${1:-dados/dsm.tif}"
if [[ $# -gt 0 ]]; then shift; fi
[[ -f "$DSM" ]] || { echo "DSM não encontrado: $DSM" >&2; exit 1; }
mkdir -p resultados
python3 planejar_telado.py "$DSM" --out resultados/diagnostico --cell 0.5
python3 quadros.py "$DSM" --out resultados/quadros "$@"
echo 'Resultados em resultados/diagnostico e resultados/quadros'
