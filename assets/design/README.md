# Synapse Hub interface foundations

Synapse Hub by Thế Vị (@TeeVee98) | MIT

Edit `hub.css` for shared roles, typography, spacing and radii. The canonical mark is
`desktop/ui/logo.svg`. Run `python scripts/sync_design.py` from the repository root
and inspect the resulting diff. The compiler embeds the values in the offline
consumers. Keep component rules outside the generated blocks. No watcher,
remote fonts or asset service is needed. Antigravity is excluded.

## Usage

- Use brand for navigation and primary actions. Keep code and active work blue.
- Use green with a verified result, rose with failure, amber with blocked or
  stale data and a neutral label for unavailable evidence or simulations.
  Preserve status text for screen readers and people with low color vision.
- Keep desktop and chat on the system color scheme. The site follows VitePress.
  VS Code uses native theme colors first. Standalone dark exports remain dark.
- Use 12 px for cards and layout gaps, 8 px for controls, and a visible focus
  outline. Avoid decorative loops. Stop inactive work when hidden.

## Checks

Run `python scripts/sync_design.py --check` and
`python -m pytest tests/contrib/test_hub_design.py tests/contrib/test_hub_design_states.py`.
Also verify reports with empty, failed and mixed data. Review at 390 px and
1190 px, in both languages, with normal and reduced motion. Rebuild Studio
and the documentation when their embedded styles change.

## Shared line icons

Edit paths in `assets/design/icons.json` on the 24-unit grid. Use
`<svg data-hub-icon="shield"></svg>` beside a visible label in a registered
template or `icon("shield")` in Studio. Give icon-only controls an accessible
name. Keep brand marks, charts and syntax symbols separate. Run
`python scripts/sync_design.py` then `python scripts/sync_icons.py` and verify
both with `--check`. Run `python -m pytest tests/contrib/test_hub_icon*.py`.
Exports embed only their referenced paths. No icon font, external requests,
watcher or Antigravity plugin changes are needed.

## Offline localization

Studio owns the skill titles in `desktop/ui/en.js` and `desktop/strings.vi.md`.
Edit the Vietnamese descriptions under `skillBenefit_*`. Run
`python scripts/sync_locales.py` to refresh chat and report copies, then
`python scripts/sync_locales.py --check` and
`python -m pytest tests/contrib/test_hub_locale*.py`. Rebuild Studio after
changing its packaged labels.

Reports accept `?lang=en` or `?lang=vi`, followed by the saved preference
on the same origin and then the document default. Only an explicit switch
stores a choice. Studio, standalone chat and the editor use their host's
settings. Keep project names, evidence, commands and status codes intact.
