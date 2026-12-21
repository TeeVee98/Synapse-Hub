# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

# Enterprise All-in-One QA Container Image
# Provides complete runtimes for Python 3.12, Node.js 20, OpenJDK Headless,
# Chromium Headless & Playwright dependencies, and Synapse-Hub CLI.

FROM python:3.12-slim-bookworm@sha256:935c3c5b12357a7e10caa9c1e6ca5692344d97cf229832ef584be2cec9fc03df

LABEL org.opencontainers.image.title="Synapse-Hub Enterprise QA" \
      org.opencontainers.image.description="Enterprise AI Agent Intelligence Hub & Autonomous Test Quality Gate" \
      org.opencontainers.image.url="https://github.com/TeeVee98/Synapse-Hub" \
      org.opencontainers.image.source="https://github.com/TeeVee98/Synapse-Hub" \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.authors="Thế Vị (@TeeVee98)"

# Core Environment Configuration
ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    LANG=C.UTF-8 \
    LC_ALL=C.UTF-8 \
    PIP_BREAK_SYSTEM_PACKAGES=1 \
    CHROME_BIN=/usr/bin/chromium \
    CHROMIUM_PATH=/usr/bin/chromium \
    PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 \
    PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium \
    PUPPETEER_SKIP_CHROMIUM_DOWNLOAD=true \
    PUPPETEER_EXECUTABLE_PATH=/usr/bin/chromium

# Install System Dependencies, Node.js 20, OpenJDK Headless, Git, and Headless Browser Libraries
# OS Reproducibility Policy: Base Debian Bookworm image is digest-pinned (@sha256) and all
# apt-get packages are pinned to exact multi-arch (amd64/arm64) Bookworm/NodeSource versions;
# release builds also emit SPDX SBOM artifacts (tools/report/generate_sbom.py).
RUN apt-get update && apt-get install -y --no-install-recommends \
    bash=5.2.15-2+b13 \
    ca-certificates=20250419~deb12u2 \
    curl=7.88.1-10+deb12u15 \
    git=1:2.39.5-0+deb12u3 \
    gnupg=2.2.40-1.1+deb12u2 \
    && mkdir -p /etc/apt/keyrings \
    && curl -fsSL https://deb.nodesource.com/gpgkey/nodesource-repo.gpg.key | gpg --dearmor -o /etc/apt/keyrings/nodesource.gpg \
    && echo "deb [signed-by=/etc/apt/keyrings/nodesource.gpg] https://deb.nodesource.com/node_20.x nodistro main" > /etc/apt/sources.list.d/nodesource.list \
    && apt-get update && apt-get install -y --no-install-recommends \
    nodejs=20.20.2-1nodesource1 \
    default-jre-headless=2:1.17-74 \
    chromium=156.0.8078.159-1~deb12u1 \
    chromium-driver=156.0.8078.159-1~deb12u1 \
    libnss3=2:3.87.1-1+deb12u4 \
    libatk1.0-0=2.46.0-5 \
    libatk-bridge2.0-0=2.46.0-5 \
    libcups2=2.4.2-3+deb12u11 \
    libdrm2=2.4.114-1+b1 \
    libxkbcommon0=1.5.0-1 \
    libxcomposite1=1:0.4.5-1 \
    libxdamage1=1:1.1.6-1 \
    libxfixes3=1:6.0.0-2 \
    libxrandr2=2:1.5.2-2+b1 \
    libgbm1=22.3.6-1+deb12u2 \
    libpango-1.0-0=1.50.12+ds-1 \
    libcairo2=1.16.0-7 \
    libasound2=1.2.8-1+b1 \
    fonts-liberation=1:1.07.4-11 \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

# Copy Synapse-Hub source into /opt/synapse-hub and install globally
WORKDIR /opt/synapse-hub
COPY . /opt/synapse-hub

# Create dedicated non-root service user and group (synapse: UID 10001, GID 10001)
RUN groupadd -g 10001 synapse \
    && useradd -u 10001 -g synapse -s /bin/bash -m synapse

# Install hermetic Python requirements (--require-hashes) and global npm package CLI
RUN pip install --no-cache-dir --require-hashes -r requirements.lock \
    && pip install --no-cache-dir --no-build-isolation --no-deps -e . \
    && npm install -g . \
    && chmod +x bin/agent-qa.js

# Setup workspace directory with least-privilege non-root ownership (no world-writable 777)
RUN mkdir -p /workspace/target /workspace/reports /input \
    && chmod -R go-w /opt/synapse-hub \
    && chmod 755 /workspace

# Switch to non-root user
USER synapse
WORKDIR /workspace

# Expose default MCP 2025/2026 Streamable HTTP port (use --transport http --host 0.0.0.0 --port 8765 with SYNAPSE_MCP_AUTH_TOKEN)
EXPOSE 8765

# Default Entrypoint & Command
ENTRYPOINT ["synapse-hub"]
CMD ["--help"]
