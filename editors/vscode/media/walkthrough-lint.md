## Eliminate Fake-Pass Tests While You Type

Synapse Hub flags the three most common test reliability bugs in real time:

- **Fixed delays** (`waitForTimeout`, `cy.wait(5000)`, `time.sleep`, `Thread.sleep`)
- **Missing or tautological assertions** (`expect(true).toBe(true)`, 0-assert tests, swallowed `catch`)
- **Clean POM violations** (raw CSS/XPath selectors directly inside test scripts)

Press **`Ctrl+.`** (`Cmd+.` on macOS) on a highlighted diagnostic to apply a safe, reversible Quick Fix — or use **`Ctrl+Alt+L`** (`Cmd+Alt+L`) to scan the entire test suite.
