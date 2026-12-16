# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
import json
import pytest
from test_policy_pack import company
import os
import shutil
import subprocess
from tools.lint.lint_policy import read_config


def native(root, pin):
    cmd = """const p=require('./bin/lib/lexer-and-roles').loadPolicy(process.argv[1]); console.log(JSON.stringify({digest:p.receipt.digest,names:p.resolve('a.py').patterns}))"""
    return subprocess.run(
        [shutil.which("node"), "-e", cmd, str(root)],
        capture_output=True,
        text=True,
        env={**os.environ, "PATH": "", "SYNAPSE_REQUIRED_POLICY_SHA256": pin},
        timeout=10,
    )


def test_positive_cli_pythonless(tmp_path):
    child, pin = company(tmp_path)
    result = native(tmp_path, pin)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {
        "digest": pin,
        "names": read_config(tmp_path)["infer_linter"]["custom_assertion_patterns"],
    }


@pytest.mark.parametrize(
    "bad",
    [
        "{}",
        '{"extends":"company.json","version":"1","quality_gates":{"mutation_min_score":81}}',
        '{"version":"1","extends":"company.json","extends":"company.json"}',
        '{"version":"1","extends":"company.json","infer_linter":null}',
    ],
)
def test_negative_parity(tmp_path, monkeypatch, bad):
    child, pin = company(tmp_path)
    child.write_text(bad)
    monkeypatch.setenv("SYNAPSE_REQUIRED_POLICY_SHA256", pin)
    with pytest.raises(ValueError):
        read_config(tmp_path)
    assert native(tmp_path, pin).returncode != 0


def test_boundary_bytes(tmp_path):
    child, pin = company(tmp_path)
    child.write_bytes(child.read_bytes().ljust(262144))
    assert native(tmp_path, pin).returncode == 0
    child.write_bytes(child.read_bytes() + b" ")
    assert native(tmp_path, pin).returncode != 0


def test_resilience_stale(tmp_path):
    company(tmp_path)
    assert native(tmp_path, "1" * 64).returncode != 0


def test_invalid_inherited_rule(tmp_path):
    import hashlib

    child, _ = company(tmp_path)
    parent = tmp_path / "company.json"
    data = json.loads(parent.read_text())
    data["infer_linter"]["disabled_rules"] = ["UNRECOGNIZED_RULE"]
    parent.write_text(json.dumps(data))
    pin = hashlib.sha256(hashlib.sha256(parent.read_bytes()).hexdigest().encode()).hexdigest()
    assert native(tmp_path, pin).returncode != 0


def test_cli_without_pin_and_nested_scope(tmp_path):
    child, _ = company(tmp_path)
    nested = tmp_path / "sub"
    nested.mkdir()
    path = nested / "explicit.json"
    path.write_text(json.dumps({"version": "1", "extends": "../company.json"}))
    script = "const p=require('./bin/lib/lexer-and-roles').loadPolicy(process.argv[1],process.argv[2]);console.log(p.resolve('a.py').patterns)"
    env = dict(os.environ)
    env.pop("SYNAPSE_REQUIRED_POLICY_SHA256", None)

    def lint(path):
        return subprocess.run(
            [shutil.which("node"), "-e", script, str(tmp_path), str(path)],
            env=env,
            capture_output=True,
            text=True,
            timeout=8,
        )

    assert lint(path).returncode != 0
    assert "done" in lint(child).stdout
    path.write_text('{"infer_linter":{"custom_assertion_patterns":["local"]}}')
    assert "local" in lint(path).stdout


def test_strict_text_and_types(tmp_path):
    child, pin = company(tmp_path)
    raw = child.read_bytes()
    for content in [
        b"\xef\xbb\xbf" + raw,
        raw.replace(b'"1"', b'"\xff"'),
        raw[:-1] + b',"quality_gates": []}',
        raw[:-1] + b',"quality_gates":{"extra":1}}',
    ]:
        child.write_bytes(content)
        assert native(tmp_path, pin).returncode != 0


def test_canonical_relative_references(tmp_path, linked_path):
    import hashlib

    root = tmp_path / "child"
    root.mkdir()
    child, pin = company(root)
    parent = root / "company.json"
    (root / "sub").mkdir()
    for ref in [str(parent), "sub/../company.json", "./company.json:alt"]:
        child.write_text(json.dumps({"extends": ref, "version": "1"}))
        if ":" in ref and os.name != "nt":
            (root / ref).write_bytes(parent.read_bytes())
        assert native(root, pin).returncode != 0
    ext_dir = tmp_path / "external_dir"
    ext_dir.mkdir()
    outside = parent.rename(ext_dir / "company.json")
    alias = linked_path(outside, root / "ext")
    child.write_text(json.dumps({"extends": alias.relative_to(root).as_posix(), "version": "1"}))
    assert native(root, pin).returncode != 0
    nested = tmp_path / "nested"
    nested.mkdir()
    leaf, _ = company(nested)
    layers = [hashlib.sha256((nested / "company.json").read_bytes()).hexdigest()]
    prev = "company.json"
    for n in range(2, 6):
        current = nested / str(n)
        current.write_text(json.dumps({"pack_version": str(n), "extends": prev}))
        layers.append(hashlib.sha256(current.read_bytes()).hexdigest())
        leaf.write_text(json.dumps({"extends": str(n), "version": "1"}))
        pin = hashlib.sha256("\n".join(layers).encode()).hexdigest()
        assert (native(nested, pin).returncode == 0) == (n <= 4)
        prev = str(n)


def test_unconfigured_node_reader(tmp_path):
    env = dict(os.environ)
    env.pop("SYNAPSE_REQUIRED_POLICY_SHA256", None)
    script = "const p=require('./bin/lib/lexer-and-roles').loadPolicy(process.argv[1]);console.log(JSON.stringify(p.exclude))"
    result = subprocess.run(
        [shutil.which("node"), "-e", script, str(tmp_path)], env=env, capture_output=True, text=True, timeout=5
    )
    assert result.returncode == 0 and json.loads(result.stdout) == []


def test_local_oversize_guard(tmp_path):
    env = dict(os.environ)
    env.pop("SYNAPSE_REQUIRED_POLICY_SHA256", None)
    child = tmp_path / "synapse.config.json"
    child.write_bytes(b"{}".ljust(262145))
    script = "require('./bin/lib/lexer-and-roles').loadPolicy(process.argv[1])"
    result = subprocess.run(
        [shutil.which("node"), "-e", script, str(tmp_path)], env=env, capture_output=True, text=True, timeout=5
    )
    assert result.returncode != 0 and "size" in result.stderr
