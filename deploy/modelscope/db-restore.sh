#!/bin/sh
set -eu
exec python /app/deploy/modelscope/database_archive.py restore "$@"
