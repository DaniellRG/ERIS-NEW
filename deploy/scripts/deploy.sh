#!/bin/bash
# deploy/scripts/deploy.sh - Script de despliegue para ERIS
# Uso: ./deploy.sh [entorno] [versión]

set -euo pipefail

ENVIRONMENT="${1:-production}"
VERSION="${2:-latest}"
PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

echo "=== Desplegando ERIS v${VERSION} en entorno ${ENVIRONMENT} ==="

# Verificar requisitos
if ! command -v docker &> /dev/null; then
    echo "ERROR: Docker no está instalado"
    exit 1
fi

if ! command -v docker-compose &> /dev/null && ! docker compose version &> /dev/null; then
    echo "ERROR: Docker Compose no está instalado"
    exit 1
fi

# Construir imagen
echo "Construyendo imagen Docker..."
docker build -t "eris:${VERSION}" -f deploy/docker/Dockerfile .

# Detener contenedor existente si existe
docker stop eris 2>/dev/null || true
docker rm eris 2>/dev/null || true

# Iniciar contenedor
echo "Iniciando contenedor Eris..."
docker-compose -f deploy/docker-compose.yml up -d

# Verificar estado
echo "Verificando estado..."
sleep 5
if curl -sf http://localhost:8080/api/status > /dev/null 2>&1; then
    echo "✓ Eris está operativo en http://localhost:8080"
else
    echo "⚠ Eris no respondió. Verificando logs..."
    docker logs eris --tail 50
    exit 1
fi

echo "=== Despliegue completado ==="
