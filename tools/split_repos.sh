#!/usr/bin/env bash
# Divide el monorepo en un repositorio por microservicio (tarea T7 / H4).
#
# Uso:
#   ./tools/split_repos.sh                 # crea ramas split/<servicio> en local
#   REMOTE=git@github.com:The-Furious-Five ./tools/split_repos.sh --push
#
# No modifica main ni el historial actual: usa `git subtree split` para generar una rama
# por servicio con solo su carpeta (y su historial). Si se pasa --push, publica cada rama
# en $REMOTE/<servicio>.git (el repositorio remoto debe existir y estar vacío).
set -euo pipefail

RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$RAIZ"
SERVICIOS=(solicitudes scoring fraude desembolsos cobranza inversionistas educacion auditoria)
PUSH=0
[[ "${1:-}" == "--push" ]] && PUSH=1

if [[ -n "$(git status --porcelain)" ]]; then
  echo "[!!] Hay cambios sin commitear. Haz commit antes de dividir repositorios."
  exit 1
fi

for svc in "${SERVICIOS[@]}"; do
  prefijo="services/$svc"
  if [[ ! -d "$prefijo" ]]; then
    echo "[--] $svc: no existe $prefijo (se omite)"
    continue
  fi
  rama="split/$svc"
  echo "[OK] Generando $rama desde $prefijo ..."
  git subtree split --prefix="$prefijo" -b "$rama" >/dev/null
  if [[ "$PUSH" == "1" ]]; then
    if [[ -z "${REMOTE:-}" ]]; then
      echo "[XX] Falta la variable REMOTE (ej. git@github.com:The-Furious-Five)."
      exit 1
    fi
    git push "$REMOTE/$svc.git" "$rama:main"
    echo "[OK] $svc publicado en $REMOTE/$svc.git"
  fi
done

echo
echo "Ramas creadas:"
git branch --list 'split/*'
echo
echo "Para inspeccionar:  git log --oneline split/auditoria | head"
echo "Para publicar:      REMOTE=git@github.com:ORG ./tools/split_repos.sh --push"
