#!/usr/bin/env bash
set -euo pipefail

source "$(cd "$(dirname "$0")" && pwd)/common.sh"
load_database_env_logged || exit 1
validate_safe_database_target_logged || exit 1

container="docpilot-infrastructure-postgres-1"
docker exec -e PGPASSWORD="$POSTGRES_PASSWORD" "$container" \
  psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -At \
  -c "SELECT o.slug || '|' || o.name || '|' || u.email || '|' || u.status
      FROM users u JOIN organizations o ON o.id=u.organization_id
      ORDER BY o.slug,u.email;"
