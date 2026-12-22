<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0082 — Bilingual command discovery

## Context

Users had to know which namespace owned a command before finding its usage. A request such as `help verify` displayed general help. Without Python, the native help advertised search but ignored the search term.

## Decision

Use `tools/core/cli_specs.json` for commands, aliases, examples, bilingual summaries, task phrases and the three quick-start paths. Load those details on demand. Python and Node.js render help from the catalog without calling a command handler.

- Use `synapse-hub help --start` to preview automation, AI assistant setup and manual QA. Add `--lang vi` for Vietnamese. Replace sample paths before running a command.
- Use `synapse-hub help lab heal` or `synapse-hub help jira` for an exact command or alias. If the topic is unknown, text mode may suggest a nearby name, and the exit status is 2. Suggestions never execute.
- Use `synapse-hub help --search "xuat excel"` for ranked matches. Optional `--group` scopes matches and spelling suggestions. Search ignores case, repeated whitespace and Vietnamese accents. An unmatched search succeeds with an empty list in JSON mode.
- Add `--json` for a list of commands or quick-start paths. A command result includes the name, namespace, domain group, aliases, localized help and examples. An invalid topic returns an empty array with exit status 2.

## Consequences

The two runtimes share catalog data. Integration tests compare structured discovery results and check that setup examples are only displayed. Spelling suggestions are advisory and can differ between runtimes. Discovering a Python command from Node.js still requires Python 3.10+ to run that command.
