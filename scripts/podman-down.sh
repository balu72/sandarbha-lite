#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$repo_root"

if ! command -v podman >/dev/null 2>&1; then
    echo "Podman is not installed." >&2
    exit 1
fi

if ! podman compose version >/dev/null 2>&1; then
    echo "A Compose provider is required for 'podman compose'. Install podman-compose and retry." >&2
    exit 1
fi

podman compose down
echo "Sandarbha containers stopped. Persistent Fuseki data was retained."
