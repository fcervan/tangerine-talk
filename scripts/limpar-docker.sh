#!/usr/bin/env bash
# Limpa as sobras de build do Docker.
#
# Cada `docker compose build` deixa a imagem anterior sem tag (12 GB enquanto a
# API carregava torch/CUDA). Sem isto, few builds enchem o disco.
#
# Só remove o que ninguém usa:
#   - imagens sem tag (dangling) que nenhum container referencia;
#   - volumes sem nenhum container vinculado;
#   - o cache de build (reconstruir é mais lento, mas nada quebra).
#
# Containers de pé, suas imagens e seus volumes não são tocados.
#
# Uso: ./scripts/limpar-docker.sh [--images] [--volumes] [--cache]

set -euo pipefail

LIMPAR_IMAGENS=1
LIMPAR_VOLUMES=0
LIMPAR_CACHE=1

for arg in "$@"; do
  case "$arg" in
    --images) LIMPAR_VOLUMES=0; LIMPAR_CACHE=0 ;;
    --volumes) LIMPAR_VOLUMES=1 ;;
    --cache) LIMPAR_CACHE=1 ;;
    -h | --help)
      sed -n '2,20p' "$0"
      exit 0
      ;;
    *)
      echo "Opção desconhecida: $arg" >&2
      exit 1
      ;;
  esac
done

if ! command -v docker >/dev/null 2>&1; then
  echo "docker não encontrado no PATH." >&2
  exit 1
fi

echo "== espaço antes =="
df -h / | tail -1

if [ "$LIMPAR_IMAGENS" -eq 1 ]; then
  echo "== imagens sem tag =="
  docker image prune -f
fi

if [ "$LIMPAR_VOLUMES" -eq 1 ]; then
  echo "== volumes sem container =="
  docker volume prune --all -f
fi

if [ "$LIMPAR_CACHE" -eq 1 ]; then
  echo "== cache de build =="
  docker builder prune -f
fi

echo "== espaço depois =="
df -h / | tail -1
