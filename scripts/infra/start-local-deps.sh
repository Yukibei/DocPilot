#!/usr/bin/env bash
set -euo pipefail
source "$(cd "$(dirname "$0")" && pwd)/common.sh"
run_logged compose -f - up --pull never -d --wait postgres redis qdrant <<'YAML'
services:
  postgres:
    image: postgres:16-alpine
  redis:
    image: redis:7-alpine
  qdrant:
    image: qdrant/qdrant:latest
    volumes:
      - qdrant-local-data:/qdrant/storage
volumes:
  qdrant-local-data:
YAML
