# Decision on packaged QA evidence

Accepted for the current source tree. MIT © Thế Vị (@TeeVee98).

Under ADR-0057, the npm archive may contain up to 1,200 files and must
stay within 5 MB compressed and 20 MB unpacked. Its MCP entry point needs to work outside the checkout with a
standard Python installation. Include the server, path checks and lint
runtime. Load optional providers on demand and omit unavailable tools from
discovery. Keep the Cursor bridge, hooks and native skills. Leave the seven
checkout-specific Cursor rules and five legacy workflow documents in Git.

Each distribution carries the English and Vietnamese WebP posters under
`synapse/media/`. These are the original first frames of the animations in
`docs/diagrams/`. Refresh them together when a demo changes. Link the full
animations on GitHub to keep the existing distribution budgets.

A successful process exit means the configured checks did not block the run.
Only executed, strict passes count toward full verification. A lint scan with
no eligible input cannot show that a project is clean. Test both package
contents and observable CLI behavior from isolated project directories.
