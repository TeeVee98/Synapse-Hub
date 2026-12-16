# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT
import pytest
from tools.lint import managed_tests as managed


@pytest.mark.parametrize("lang,body", [
    (".java", "assertEquals(42, actual);"), (".java", "Assertions.assertThrows(Error.class, () -> run());"),
    (".java", "soft.assertEquals(a,b); soft.assertAll();"),
    (".cs", "Assert.That(total, Is.EqualTo(42));"), (".cs", "Assert.Throws<Failure>(() => Act());"),
    (".cs", "await Expect(Page).ToHaveTitleAsync(title);")
])
def test_positive_assertions(lang, body):
    assert managed.verified(body, lang)


@pytest.mark.parametrize("lang,body", [
    (".java", "soft.assertEquals(a,b);"), (".java", "assertTrue(true);"),
    (".cs", "Expect(Page).ToHaveTitleAsync(title);"), (".cs", "Expect(Page);"),
    (".cs", "Assert.AreEqual(x,x);"), (".java", "Assert.something();")
])
def test_negative_nonverification(lang, body):
    assert not managed.verified(body, lang)


def test_boundary_incomplete():
    assert managed.spans("@Test void broken() {", ".java") == []
    assert managed.spans("", ".cs") == []


def test_cli_method_spans():
    source = "@BeforeEach void setup() { assertTrue(ok); }\n@ParameterizedTest\n@ValueSource(ints={1,2})\nvoid places(int n) { if(ok) { act(); } }\n@Test(expectedExceptions=Error.class) public void rejects() { submit(); }"
    spans = managed.spans(source, ".java")
    assert [line for line, body in spans] == [2, 5]
    assert not managed.verified(spans[0][1], ".java")
    assert managed.verified(spans[1][1], ".java")
    cases = "[TestCase(1)] public async Task Checks(int i) { await Expect(Page).ToBeVisibleAsync(); }"
    assert len(managed.spans(cases, ".cs")) == 1


def test_mixed_directory_cli(tmp_path):
    import json
    from pathlib import Path
    import subprocess
    entry = Path(__file__).resolve().parents[2] / "bin/agent-qa.js"
    (tmp_path / "ok.spec.ts").write_text("test('ok', () => { expect(x).toEqual(y); });")
    (tmp_path / "Receipt.cs").write_text("""
class Receipt {
    [Test] public async Task Works() { await Expect(Page).ToHaveTitleAsync(title); }
    [TestCase(1)] public void Broken(int n) { Page.Click(); }
    [Test] public async Task Pending() { Expect(Page).ToHaveTitleAsync(title); }
    [Test] public void Sleeps() { Thread.Sleep(3000); Assert.That(a, Is.True); }
}""")
    cmd = ["node", str(entry), "lint", str(tmp_path), "--format", "json"]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
    assert result.returncode == 1, result.stderr
    data = json.loads(result.stdout)
    assert data["total_scripts"] == 2
    defects = {(d["type"], d["line"]) for d in data["all_defects"]}
    assert ("FAKE_PASS_NO_ASSERTION", 4) in defects
    assert ("UNAWAITED_ASYNC_ASSERTION", 5) in defects
    assert ("EXCESSIVE_HARD_DELAY", 6) in defects
    assert all(line != 3 for _, line in defects)
    assert subprocess.run(cmd + ["--engine", "native-js"], capture_output=True, timeout=20).returncode == 2


def test_junit_and_testng_method_scope():
    from tools.lint.infer_linter import analyze_script
    source = """
class Orders {
    @Test void valid() { assertEquals(2, total); }
    @Test void missing() { submit(); }
    @Test(expectedExceptions = Failure.class) public void rejects() { submit(); }
    @Test public void pending() { soft.assertEquals(x, y); }
}"""
    findings = analyze_script("OrdersTest.java", source_content=source)["defects"]
    assert {d["line"] for d in findings} == {4, 6}

def test_method_boundaries_and_custom_calls():
    method, = managed.managed_spans("[Test]\npublic void Invoice() {\n Confirm();\n}", ".cs")
    assert (method.name, method.start_line, method.end_line) == ("Invoice", 1, 4)
    assert managed.custom_call(method.body, ("Confirm",))
    assert not managed.custom_call(method.body, ("Other",))
    assert managed.spans("[Test] public class Setup { public void Init() {} }", ".cs") == []
    assert managed.spans("@Test int n; void run() {}", ".java") == []
