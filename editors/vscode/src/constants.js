// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
// Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

/**
 * Diagnostic codes and error signatures used by the Synapse Hub in-editor linter.
 */
const DIAGNOSTIC_CODES = {
  STATIC_SLEEP: 'synapse-static-sleep',
  TAUTOLOGY: 'synapse-tautology',
  SWALLOWED_EXCEPTION: 'synapse-swallowed-exception',
  CLEAN_POM_VIOLATION: 'synapse-clean-pom-violation',
  EMPTY_TEST: 'synapse-empty-test',
  UNAWAITED_EXPECT: 'synapse-unawaited-expect',
  DANGLING_EXPECT: 'synapse-dangling-expect'
};

// Match the call head only. Argument boundaries come from the masked delimiter index.
const PLAYWRIGHT_DELAY_START = /\b\w+\s*\??\.\s*waitForTimeout\s*(?:\?\.\s*)?\(/g;

const SLEEP_PATTERNS = [
  {
    regex: /(?:await\s+)?sleep\s*\(\s*\d+\s*\)/g,
    lang: ['javascript', 'typescript', 'javascriptreact', 'typescriptreact'],
    desc: "Replace the delay with a check for the expected outcome"
  },
  {
    regex: /cy\.wait\s*\(\s*\d+\s*\)/g,
    lang: ['javascript', 'typescript', 'javascriptreact', 'typescriptreact'],
    desc: "Replace the delay with a check for the expected outcome"
  },
  {
    regex: /time\.sleep\s*\(\s*[\d.]+\s*\)/g,
    lang: ['python'],
    desc: "Replace the delay with a check for the expected outcome"
  },
  {
    regex: /Thread\.sleep\s*\(\s*\d+\s*\)/g,
    lang: ['groovy', 'java'],
    desc: "Replace the delay with a check for the expected outcome"
  }
];

const TAUTOLOGY_PATTERNS = [
  {
    regex: /expect\s*\(\s*(true|false|1|0)\s*\)\.to(?:Be|Equal)\s*\(\s*\1\s*\)/g,
    lang: ['javascript', 'typescript', 'javascriptreact', 'typescriptreact'],
    replacement: "// TODO: Replace with semantic assertion: await expect(locator).toBeVisible();",
    desc: "Replace tautological assertion with semantic locator check"
  },
  {
    regex: /assert\s+(?:True\b|1\s*==\s*1\b)/g,
    lang: ['python'],
    replacement: "# TODO: Replace with semantic assert: assert actual == expected",
    desc: "Replace tautological assertion with functional check"
  },
  {
    regex: /assertTrue\s*\(\s*true\s*\)/g,
    lang: ['groovy', 'java'],
    replacement: "// TODO: Replace with semantic assertion",
    desc: "Replace assertTrue(true) with functional verification"
  }
];

const SWALLOWED_EXCEPTION_PATTERNS = [
  {
    regex: /except(?:\s+[a-zA-Z0-9_]+)?\s*:\s*\n\s+(?:pass|_ = (?:err|e|False|None))\b/g,
    lang: ['python'],
    replacement: "except Exception as err:\n        # Log and preserve failure traceability\n        raise",
    desc: "Replace empty pass or dummy suppression with logged re-raise"
  },
  {
    regex: /catch\s*\([^\)]*\)\s*\{\s*(?:(?:const|let|var)\s+_\s*=\s*[a-zA-Z0-9_]+;?)?\s*\}/g,
    lang: ['javascript', 'typescript', 'groovy', 'java'],
    replacement: "catch (err) {\n    console.error('Test execution error:', err);\n    throw err;\n  }",
    desc: "Replace empty catch block or dummy suppression with error logging and throw"
  }
];

const RAW_XPATH_PATTERNS = [
  {
    regex: /\bpage\.(?:locator|click|fill|check|selectOption)\s*\(\s*(['"\x60])(?:\\.|(?!\1)[^\\\n])+\1\s*[,)]/g,
    lang: ['javascript', 'typescript', 'javascriptreact', 'typescriptreact'],
    desc: "Extract raw XPath selector into a Page Class extending BasePage"
  },
  {
    regex: /findTestObject\s*\(\s*['"][^'"]+['"]\s*\)/g,
    lang: ['groovy'],
    desc: "Encapsulate findTestObject inside Page Class method"
  }
];

const PLAYWRIGHT_ASYNC_MATCHERS = (
  'toBeVisible|toBeHidden|toHaveText|toHaveValue|toHaveCount|toBeEnabled|toBeDisabled|' +
  'toBeChecked|toHaveURL|toContainText|toHaveTitle|toHaveAttribute|toHaveClass|toHaveId|' +
  'toBeFocused|toBeEmpty|toBeAttached|toBeInViewport|toBeOK'
);

const UNAWAITED_EXPECT_PATTERNS = [
  {
    regex: new RegExp(`(^|[^a-zA-Z0-9_\\s])\\s*(expect\\s*\\([^;\\n]+\\)\\s*(?:\\.\\s*not)?\\s*\\.\\s*(?:${PLAYWRIGHT_ASYNC_MATCHERS})\\s*\\()`, 'g'),
    lang: ['javascript', 'typescript', 'javascriptreact', 'typescriptreact'],
    desc: "Prepend missing 'await' to Playwright async assertion"
  }
];

const DANGLING_EXPECT_PATTERNS = [
  {
    regex: /(?:await\s+)?expect\s*\([^;\n]+\)\s*;/g,
    lang: ['javascript', 'typescript', 'javascriptreact', 'typescriptreact'],
    desc: "Append missing matcher: expect(locator).toBeVisible();"
  }
];

module.exports = {
  DIAGNOSTIC_CODES,
  PLAYWRIGHT_DELAY_START,
  SLEEP_PATTERNS,
  TAUTOLOGY_PATTERNS,
  SWALLOWED_EXCEPTION_PATTERNS,
  RAW_XPATH_PATTERNS,
  UNAWAITED_EXPECT_PATTERNS,
  DANGLING_EXPECT_PATTERNS
};
