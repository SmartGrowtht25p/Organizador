#!/usr/bin/env bash
# Uso: ./scripts/nuevo_vuelo.sh <cliente> <finca> <AAAA-MM-DD> <mavic3m|mavic3t>
set -euo pipefail
[ $# -eq 4 ] || { echo "Uso: $0 <cliente> <finca> <AAAA-MM-DD> <mavic3m|mavic3t>"; exit 1; }
cliente=$1; finca=$2; fecha=$3; sensor=$4
raiz="$(cd "$(dirname "$0")/.." && pwd)"
tpl="$raiz/plantillas/proyecto"
dc="$raiz/proyectos/$cliente"; df="$dc/$finca"; dv="$df/vuelos/${fecha}_${sensor}"

[ -e "$dv" ] && { echo "Ya existe: $dv"; exit 1; }
mkdir -p "$df/limites" "$dv"/{01_crudos,02_ortomosaicos,03_analisis,04_entregables}
[ -f "$dc/cliente.yaml" ] || cp "$tpl/cliente.yaml" "$dc/cliente.yaml"
[ -f "$df/finca.yaml" ]   || sed "s/^finca: \"\"/finca: \"$finca\"/" "$tpl/finca.yaml" > "$df/finca.yaml"
sed -e "s/^fecha_vuelo: \"\"/fecha_vuelo: \"$fecha\"/" -e "s/^sensor: mavic3m .*/sensor: $sensor/" \
  "$tpl/proyecto.yaml" > "$dv/proyecto.yaml"
printf '# Notas — %s / %s / %s\n\n' "$cliente" "$finca" "$fecha" > "$dv/notas.md"
touch "$df/limites/.gitkeep" "$dv/03_analisis/.gitkeep" "$dv/04_entregables/.gitkeep"
echo "Creado: $dv"
echo "Completar: $df/finca.yaml, $dv/proyecto.yaml y cargar $df/limites/cuarteles.gpkg"
