# Synapse Hub 10.5 client guide

Synapse Hub by Thế Vị (@TeeVee98), MIT License.

Use the installed executable from your project. `synapse-hub help --all` lists commands offline.
`synapse-hub help --search memory` finds related commands. Run `synapse-hub help COMMAND` for examples.

## Inspect before making changes

- `synapse-hub capabilities --json` lists command modules and project templates. Check browsers, databases and external services separately.
- `synapse-hub doctor --offline --json` runs six local checks. Add `--strict` for a nonzero exit on failed checks. `doctor --repair` shows the same fixes for review without installing software or editing files.
- `synapse-hub upgrade --preview --hosts codex --json` previews global host configuration changes for the installed version. It does not query npm or install a version. Use `sync-hosts --dry-run` for advanced options.

## Start a project

Run `synapse-hub new --interactive`, or search with `synapse-hub examples --search k6`.
Use `synapse-hub examples --copy performance ./load-tests` to create a project without overwriting an existing directory.
The same templates work with `new PROJECT --template NAME --profile starter`.

| Template | What to expect |
| --- | --- |
| playwright, cypress | TypeScript CRM or JavaScript checkout. Install the dependencies in the generated project. |
| pytest, selenium | Python API or WebDriver tests. Install from requirements.txt. |
| katalon | Open the project in Katalon Studio. |
| playwright-python | The Python login example uses a simulated page. Replace the fixture with a real browser for live evidence. |
| mobile | Pytest uses a mock by default. For a real device install Appium-Python-Client, configure capabilities and set SYNAPSE_MOBILE_MODE=device and APPIUM_SERVER_URL. Maestro flows require the Maestro CLI. |
| performance | Select k6, Locust or JMeter, review the sample data and configure an authorized endpoint and load limits before execution. |

## Reuse local QA tools

| Example | Effect |
| --- | --- |
| `tokens --file session.jsonl` | Audit a local session transcript. |
| `watch tests --once` | Scan once. Omit --once to keep watching. |
| `task-memory init --dir .synapse/memory` | Create planning, findings and progress files. |
| `memory-os init` | Create a local SQLite store in .agent_memory/qa_memory.db. Use `memory-os --db-path PATH init` for a different location. The alias `qa-memory` uses the same store. |
| `skill-vault --list` | List reusable page primitives in the local vault. |
| `distill-skill SKILL.md --out-dir derived` | Generate work and persona guides. |
| `brain-index --dir notes --dry-run` | Check Markdown links without writing an index. |
| `db-sandbox audit --db-path sample.db --json` | Inspect a disposable test database. Review engine prerequisites before use. |
| `harvest --suggest --json` | Review suggested rules before applying any changes. |

Prefix each example with `synapse-hub`. Store credentials outside project files.
