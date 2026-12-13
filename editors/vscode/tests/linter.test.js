// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
// Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

const assert = require('assert');
const { lintDocumentText } = require('../src/linter');
const { DIAGNOSTIC_CODES } = require('../src/constants');

console.log('🧪 Starting Synapse Hub VS Code Extension Unit Tests...\n');

let passCount = 0;
let failCount = 0;

function it(name, fn) {
  try {
    fn();
    console.log(`  ✓ ${name}`);
    passCount++;
  } catch (err) {
    console.error(`  ✗ ${name}`);
    console.error(`    ${err.message}`);
    failCount++;
  }
}

// 1. Static Sleep Tests
it('Detects Playwright page.waitForTimeout', () => {
  const code = "await page.waitForTimeout(5000);";
  const diags = lintDocumentText(code, 'typescript', 'tests/e2e.spec.ts', null);
  const found = diags.find(d => d.code === DIAGNOSTIC_CODES.STATIC_SLEEP);
  assert.ok(found, 'Expected STATIC_SLEEP diagnostic for waitForTimeout');
});

it('Detects Cypress cy.wait with static milliseconds', () => {
  const code = "cy.get('.btn').click(); cy.wait(3000);";
  const diags = lintDocumentText(code, 'javascript', 'tests/cypress.spec.js', null);
  const found = diags.find(d => d.code === DIAGNOSTIC_CODES.STATIC_SLEEP);
  assert.ok(found, 'Expected STATIC_SLEEP diagnostic for cy.wait');
});

it('Detects Python time.sleep', () => {
  const code = "time.sleep(2.5)";
  const diags = lintDocumentText(code, 'python', 'tests/test_flow.py', null);
  const found = diags.find(d => d.code === DIAGNOSTIC_CODES.STATIC_SLEEP);
  assert.ok(found, 'Expected STATIC_SLEEP diagnostic for time.sleep');
});

it('Detects Java/Groovy Thread.sleep', () => {
  const code = "Thread.sleep(1000)";
  const diags = lintDocumentText(code, 'groovy', 'Scripts/LoginTest.groovy', null);
  const found = diags.find(d => d.code === DIAGNOSTIC_CODES.STATIC_SLEEP);
  assert.ok(found, 'Expected STATIC_SLEEP diagnostic for Thread.sleep');
});

// 2. Tautology & Fake Pass Tests
it('Detects expect(true).toBe(true) and expect(false).toBe(false)', () => {
  const code = "expect(true).toBe(true);\nexpect(false).toBe(false);";
  const diags = lintDocumentText(code, 'typescript', 'tests/test.spec.ts', null);
  const tautologies = diags.filter(d => d.code === DIAGNOSTIC_CODES.TAUTOLOGY);
  assert.strictEqual(tautologies.length, 2, 'Expected 2 TAUTOLOGY diagnostics');
});

it('Detects expect(1).toBe(1)', () => {
  const code = "expect(1).toBe(1);";
  const diags = lintDocumentText(code, 'javascript', 'tests/test.spec.js', null);
  const found = diags.find(d => d.code === DIAGNOSTIC_CODES.TAUTOLOGY);
  assert.ok(found, 'Expected TAUTOLOGY diagnostic for expect(1).toBe(1)');
});

it('Detects Python assert True and assert 1 == 1', () => {
  const code = "assert True\nassert 1 == 1";
  const diags = lintDocumentText(code, 'python', 'tests/test_auth.py', null);
  const tautologies = diags.filter(d => d.code === DIAGNOSTIC_CODES.TAUTOLOGY);
  assert.strictEqual(tautologies.length, 2, 'Expected 2 TAUTOLOGY diagnostics for Python');
});

// 3. Swallowed Exceptions & Dummy Suppressions
it('Detects Python except pass and except _ = err', () => {
  const code = "try:\n    do_work()\nexcept Exception:\n    pass\n\ntry:\n    do_work()\nexcept Exception:\n    _ = err";
  const diags = lintDocumentText(code, 'python', 'tests/test_api.py', null);
  const swallowed = diags.filter(d => d.code === DIAGNOSTIC_CODES.SWALLOWED_EXCEPTION);
  assert.strictEqual(swallowed.length, 2, 'Expected 2 SWALLOWED_EXCEPTION diagnostics for Python');
});

it('Detects JavaScript empty catch and dummy suppression', () => {
  const code = "try { fn(); } catch (e) {}\ntry { fn(); } catch (e) { const _ = e; }";
  const diags = lintDocumentText(code, 'typescript', 'tests/test_ui.spec.ts', null);
  const swallowed = diags.filter(d => d.code === DIAGNOSTIC_CODES.SWALLOWED_EXCEPTION);
  assert.strictEqual(swallowed.length, 2, 'Expected 2 SWALLOWED_EXCEPTION diagnostics for JavaScript');
});

// 4. Clean POM Raw Selector Violations
it('Detects raw XPath in test script', () => {
  const xpath = (axis,tag,id) => axis + tag + '[@id="' + id + '"]';
  const code = "await page.locator('" + xpath('//','button','login') + "').click();";
  const diags = lintDocumentText(code, 'typescript', 'tests/e2e.spec.ts', null);
  const found = diags.find(d => d.code === DIAGNOSTIC_CODES.CLEAN_POM_VIOLATION);
  assert.ok(found, 'Expected CLEAN_POM_VIOLATION for raw xpath in test file');
});

// 5. Unawaited Expect in Playwright
it('Detects unawaited expect in Playwright test', () => {
  const code = "expect(page.locator('.title')).toBeVisible();";
  const diags = lintDocumentText(code, 'typescript', 'tests/e2e.spec.ts', null);
  const found = diags.find(d => d.code === DIAGNOSTIC_CODES.UNAWAITED_EXPECT);
  assert.ok(found, 'Expected UNAWAITED_EXPECT diagnostic');
});

console.log(`\n==================================================`);
console.log(`Total: ${passCount + failCount} | Passed: ${passCount} | Failed: ${failCount}`);
console.log(`==================================================`);

if (failCount > 0) {
  process.exit(1);
} else {
  console.log('🎉 All VS Code Extension Unit Tests Passed Successfully!\n');
}


const test = require('node:test');
test('positive CSS and zero checks, negative comments and page objects, boundary empty and fallback', () => {
  const scan = (s, file = 'tests/a.spec.tsx', strictCleanPom = true) =>
    lintDocumentText(s, 'typescriptreact', file, null, {strictCleanPom}).map(d => d.code);
  const source = "it('a',async()=>{await page.click('#save'); await page.waitForTimeout(ms);});";
  assert.deepStrictEqual(scan(source).sort(), ['synapse-clean-pom-violation','synapse-empty-test','synapse-static-sleep']);
  assert.deepStrictEqual(scan(source, undefined, false).sort(), ['synapse-empty-test','synapse-static-sleep']);
  assert.deepStrictEqual(scan("// " + source), []);
  assert.deepStrictEqual(scan('const hint = "page.waitForTimeout(33)";'), []);
  assert.deepStrictEqual(scan("page.locator('#save')", 'tests/pages/SavePage.tsx'), []);
  assert.deepStrictEqual(scan("it('a', async()=>{"), []);
  assert.deepStrictEqual(scan("it('a', async()=>{});it('b',async()=>{await cartPage.checkTotal()});"), ['synapse-empty-test','synapse-empty-test']);
  assert.deepStrictEqual(scan("it('a',()=>{expect(result).toBe(2);});"), []);
});

test('preserves UTF-16 positions, ignores incomplete blocks and rejects fake assertions',()=>{
  const scan=source=>lintDocumentText(source,'typescript','a.spec.ts',null);
  for (const literal of ['true','false']) {
    assert.ok(scan('test("x",()=>{expect('+literal+').toBe('+literal+');})')
      .some(d=>d.code===DIAGNOSTIC_CODES.EMPTY_TEST));
  }
  assert.deepEqual(scan('test("x",()=>{run(});)'),[]);
  const prefix='// check\r\n/*😀*/  ';
  const [finding]=scan(prefix+'page.waitForTimeout(8);');
  assert.equal(finding.range.start.line,1);
  assert.deepStrictEqual(finding.range,{start:{line:1,character:8},end:{line:1,character:30}});
  assert.ok(finding.range.end.character>finding.range.start.character);
  assert.equal(scan('page.waitForTimeout(1);\n'.repeat(501)).length,500);
});

test('quoted closing parentheses do not turn valid assertions into dangling calls',()=>{
  const scan=text=>lintDocumentText(text,'typescript','a.spec.ts',null);
  assert.deepStrictEqual(scan("expect(format(')')).toBe(')');"),[]);
  assert.deepStrictEqual(scan("expect(true).toBe(false);"),[]);
  assert.deepStrictEqual(scan("expect(')...');").map(d=>d.code),[DIAGNOSTIC_CODES.DANGLING_EXPECT]);
  assert.deepStrictEqual(scan('// page.waitForTimeout(1);\n'.repeat(501)+'page.waitForTimeout(3);')
    .map(d=>d.range.start),[{line:501,character:0}]);
});

test('dynamic selectors and selectors in comments do not count as raw literals',()=>{
  for (const expr of ["page.locator(`#id-${row}`)", "page.click(id)", "/* page.click('#login') */"]) {
    assert.deepStrictEqual(lintDocumentText(expr,'typescript','a.spec.ts',null),[]);
  }
});

test('a Page action or a verifier name alone cannot certify an assertion',()=>{
  const scan=(text,options)=>lintDocumentText(text,'typescript','cart.spec.ts',null,options)
    .filter(d=>d.code===DIAGNOSTIC_CODES.EMPTY_TEST).map(d=>d.range.start.line);
  const cases=[
    "test('a',async()=>{await cartPage.save();});",
    "it('b',async()=>{await cartPage.checkTotal();});",
    "test('c',async()=>{await cartPage.save(); expect(total).toBe(5);});",
    "test('d',async()=>{await cartPage.save(); /* expect(ok).toBe(1); */});",
    "test.fixme('e',async()=>{await cartPage.click();});"
  ];
  assert.deepStrictEqual(scan(cases.join('\n')),[0,1,3,4]);
  const local = "test('cart',async()=>{const cart = new CartPage(page); await cart.checkTotal();});";
  const pageChecks = new Map([['CartPage',new Set(['checkTotal'])]]);
  assert.deepStrictEqual(scan(local),[0]);
  assert.deepStrictEqual(scan(local,{pageChecks}),[]);
  assert.deepStrictEqual(scan(local.replace('CartPage','OtherPage'),{pageChecks}),[0]);
  assert.deepStrictEqual(scan(local.replace('checkTotal','save'),{pageChecks}),[0]);
  assert.deepStrictEqual(scan(local.replace('cart.checkTotal','other.checkTotal'),{pageChecks}),[0]);
});
test('balanced delay spans are exact for nested arguments, comments, CRLF and siblings',()=>{
  const scan=source=>lintDocumentText(source,'typescript','cart.spec.ts',null)
    .filter(d=>d.code===DIAGNOSTIC_CODES.STATIC_SLEEP);
  for (const argument of ['getDelay()', 'Math.max(10, backoff(attempt))', "delay(')')", 'f(/* ) */ 10)',
    'getDelay({steps:[1,2]})', 'config?.delay() ?? 100', 'getDelay(\x60)\x60)']) {
    const call='page.waitForTimeout('+argument+')';
    const prefix='/*😀*/ await ';
    const findings=scan(prefix+call+'; '+call+';');
    assert.equal(findings.length,2,argument);
    assert.deepStrictEqual(findings.map(d=>d.range),[prefix.length,prefix.length+call.length+2].map(character=>({
      start:{line:0,character},end:{line:0,character:character+call.length}
    })));
  }
  const head='page.waitForTimeout(';
  assert.deepStrictEqual(scan(head+'\r\n getDelay()\r\n);')[0].range,
    {start:{line:0,character:0},end:{line:0,character:head.length}});
  for (const invalid of ['getDelay()', 'getDelay(', ')',' /* skip */ )','getDelay(])', 'getDelay();\nother()'])
    assert.deepStrictEqual(scan(head+invalid),[]);
  assert.deepStrictEqual(scan("// "+head+"getDelay())\nconst note = 'page.waitForTimeout(getDelay())';"),[]);
  assert.deepStrictEqual(scan('page.waitForTimeout(2999);page.waitForTimeout(3000);').map(d=>d.severity),
    ['Warning','Error']);
});
