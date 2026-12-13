#!/usr/bin/env bash
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
# SPDX-License-Identifier: MIT
set -euo pipefail

# Each container receives a fresh, size-limited tmpfs as its working directory.
# Exclude old reports so input files cannot redirect the persistent output.
cd /workspace/target
tar -C /input --exclude=./reports -cf - . | tar --no-same-owner --no-same-permissions --no-overwrite-dir -xf -
ln -s /workspace/reports reports
if [[ ${1:-} == --shell ]]; then
    shift
    exec /bin/bash "$@"
fi
exec synapse-hub "$@"
