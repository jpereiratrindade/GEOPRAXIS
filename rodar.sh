#!/usr/bin/env bash
set -euo pipefail
usage() {
  echo "Uso: bash rodar.sh [imagem.tif] [parâmetros dos quadros]"
  echo "Sem imagem como argumento, solicita o caminho do GeoTIFF."
  echo "Caminhos relativos são resolvidos a partir da pasta atual."
}
if [[ ${1:-} == --help || ${1:-} == -h ]]; then usage; exit 0; fi
DSM=""
if [[ $# -gt 0 && $1 != --* ]]; then
  DSM="$1"
  shift
else
  printf 'Informe o caminho do GeoTIFF de elevação (.tif): ' >&2
  if ! IFS= read -r DSM || [[ -z "$DSM" ]]; then
    echo 'Nenhuma imagem informada. Passe o caminho como primeiro argumento.' >&2
    exit 1
  fi
fi
[[ -f "$DSM" && -r "$DSM" ]] || { echo "Imagem não encontrada ou sem permissão de leitura: $DSM" >&2; exit 1; }
DSM="$(realpath -- "$DSM")"
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
echo "Imagem selecionada: $DSM"
OUT="resultados/$(basename "${DSM%.*}")_$(date +%Y%m%d_%H%M%S)_$$"
mkdir -p "$OUT"
export MPLBACKEND=Agg
python3 planejar_telado.py "$DSM" --out "$OUT/diagnostico" --cell 0.5
python3 quadros.py "$DSM" --out "$OUT/quadros" "$@"
echo "Resultados: $PWD/$OUT"
