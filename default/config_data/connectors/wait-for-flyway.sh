#!/bin/sh
# Wait until Flyway drops /data/.migrations_done
MARKER=/data/.migrations_done
echo "⏳  Waiting for Flyway marker $MARKER …"
while [ ! -f "$MARKER" ]; do
  sleep 2
done
echo "✅  Flyway finished – starting application"
exec "$@"