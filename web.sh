#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
if ! python3 -c 'import flask, rasterio, scipy, matplotlib, pyproj, shapefile, shapely' >/dev/null 2>&1; then
  echo 'Execute no Toolbox: toolbox run --container telado-lab bash web.sh' >&2
  exit 1
fi
exec python3 web_app.py "$@"
