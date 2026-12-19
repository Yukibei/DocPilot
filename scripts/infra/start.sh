#!/usr/bin/env bash
set -euo pipefail

source "$(cd "$(dirname "$0")" && pwd)/common.sh"

run_logged compose config --quiet
run_logged compose up -d --wait postgres redis minio qdrant
run_logged compose up --no-deps minio-init
