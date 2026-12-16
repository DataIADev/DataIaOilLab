#!/usr/bin/env bash
# Ejecutar dentro del servicio web.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
exec python manage.py etl_lcm "$@"
