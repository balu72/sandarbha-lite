#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$repo_root"

if ! command -v podman >/dev/null 2>&1; then
    echo "Podman is not installed." >&2
    exit 1
fi

if ! podman info >/dev/null 2>&1; then
    echo "Podman is not running. On macOS, initialize once with 'podman machine init', then run 'podman machine start'." >&2
    exit 1
fi

if ! podman compose version >/dev/null 2>&1; then
    echo "A Compose provider is required for 'podman compose'. Install podman-compose and retry." >&2
    exit 1
fi

echo "Starting Fuseki..."
podman compose up -d fuseki

echo "Initializing the Sandarbha ontology..."
podman compose run --rm fuseki-init

echo "Building and starting the Sandarbha API..."
podman compose up -d --build --no-deps api

echo "Sandarbha is running:"
echo "  API:    http://localhost:<SANDARBHA_PORT> (default: 5000)"
echo "  Fuseki: http://localhost:3030"
