#!/usr/bin/env bash
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
# SPDX-License-Identifier: MIT
set -euo pipefail

if [[ $# -lt 3 || ! $1 =~ ^v[0-9]+\.[0-9]+\.[0-9]+([-+][a-zA-Z0-9.+-]+)?$ || ! $2 =~ ^sha256:[0-9a-f]{64}$ ]]; then
    echo "Usage: $0 RELEASE_TAG SHA256_DIGEST {verify|lint|analyze|mutate|shell} [ARGS...]" >&2
    exit 2
fi
repo=TeeVee98/Synapse-Hub
image="ghcr.io/teevee98/synapse-hub@$2"
tag=$1
service=$3
shift 3
case "$service" in
    verify|lint|analyze|mutate|shell) ;;
    *) echo "Unknown Compose service: $service" >&2; exit 2 ;;
esac

gh attestation verify "oci://$image" --repo "$repo" \
    --signer-workflow "$repo/.github/workflows/docker.yml" --source-ref "refs/tags/$tag" \
    --predicate-type https://slsa.dev/provenance/v1 --deny-self-hosted-runners
docker pull "$image"
hub_dir=$(cd "$(dirname "$0")/.." && pwd)
cd "$hub_dir"
export SYNAPSE_IMAGE="$image"
if [[ $# -gt 0 && $service != shell ]]; then
    set -- "$service" "$@"
fi
exec docker compose -f "$hub_dir/docker-compose.yml" run --rm --no-deps --pull never "$service" "$@"
