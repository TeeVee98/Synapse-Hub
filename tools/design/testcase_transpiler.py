#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
Synapse Hub Manual QC-to-Automation Transpiler & Scaffolder
------------------------------------------------------------
Transforms manual test cases (Markdown, natural language steps, or Gherkin)
into production-ready, Clean POM Page Classes and Test Specs (Playwright TS / Pytest Python)
with zero fake-passes, zero hard sleeps, and strict flat architecture.
"""

import json
from pathlib import Path
import os
import re
import argparse
from typing import Any, Dict, Optional, Tuple

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, "..", ".."))


def parse_markdown_testcase(content: str) -> Dict[str, Any]:
    """Extracts test metadata, steps, inputs, and expected verifications from Markdown."""
    lines = content.splitlines()
    title = "GeneratedTest"
    precondition = ""
    steps = []
    expectations = []

    current_section = None

    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue

        # Section detection
        if re.search(r"^(?:##|###)?\s*(?:bước thực hiện|các bước|test steps|steps):?", stripped, re.I):
            current_section = "STEPS"
            continue
        elif re.search(r"^(?:##|###)?\s*(?:kết quả mong đợi|expected(?: results?)?|expectations):?", stripped, re.I):
            current_section = "EXPECT"
            continue

        # Title detection (H1 only, before any section)
        if stripped.startswith("# ") and not current_section:
            title_text = re.sub(r"^#\s*", "", stripped).strip()
            title = re.sub(r"[^\w\s-]", "", title_text).strip()
            continue

        # Item parsing
        if current_section == "STEPS":
            if re.match(r"^(?:\d+[\.\)]|[-*])\s+", stripped):
                step_text = re.sub(r"^(?:\d+[\.\)]|[-*])\s+", "", stripped)
                steps.append(step_text)
        elif current_section == "EXPECT":
            if re.match(r"^(?:\d+[\.\)]|[-*])\s+", stripped):
                exp_text = re.sub(r"^(?:\d+[\.\)]|[-*])\s+", "", stripped)
                expectations.append(exp_text)

    # Fallback if no explicit sections were parsed
    if not steps and not expectations:
        for line in lines:
            stripped = line.strip()
            if re.match(r"^\d+[\.\)]\s+", stripped):
                steps.append(re.sub(r"^\d+[\.\)]\s+", "", stripped))

    return {
        "title": title or "SampleWorkflow",
        "precondition": precondition,
        "steps": steps,
        "expectations": expectations
    }


def to_pascal_case(text: str) -> str:
    """Converts a phrase into PascalCase."""
    words = re.findall(r"[^\W_]+", text)
    if not words:
        return "CustomPage"
    return "".join(w.capitalize() for w in words)


def to_camel_case(text: str) -> str:
    """Converts a phrase into camelCase."""
    pascal = to_pascal_case(text)
    if not pascal:
        return "customMethod"
    return pascal[0].lower() + pascal[1:]


def transpile_to_playwright_ts(tc_data: Dict[str, Any], *, use_base: bool = False) -> Tuple[str, str, str, str]:
    """Render actions and observable outcomes into a page and its sibling spec."""
    title = tc_data.get("title") or "AppWorkflow"
    name = to_pascal_case(title)
    if name[0].isdigit():
        name = "Workflow" + name
    if not name.endswith("Page") or name in {"Page", "BasePage"}:
        name += "Page"
    instance = to_camel_case(name)
    methods, calls = [], []
    used = {"navigate"}
    quote = json.dumps

    def add(method: str, body: str, arg: Optional[str] = None) -> None:
        unique = method
        for suffix in range(2, len(used) + 3):
            if unique not in used:
                break
            unique = method + str(suffix)
        used.add(unique)
        params = "value: string" if arg is not None else ""
        methods.append(f"    async {unique}({params}): Promise<void> {{\n        {body}\n    }}")
        calls.append(f"    await {instance}.{unique}({quote(arg) if arg is not None else ''});")

    for idx, step in enumerate(tc_data.get("steps") or [], 1):
        match = re.search(r"""(["'])(.*?)\1""", step)
        value = match.group(2) if match else None
        rest = (step[:match.start()] + step[match.end():]) if match else step
        words = rest.split(maxsplit=1)
        verb = words[0].casefold() if words else ""
        target = words[1] if len(words) > 1 else ""
        if verb in {"nhập", "fill", "type", "enter", "input"} and value is not None:
            field = re.sub(r"(?i)\b(vào|ô|trường|field|with|in)\b", "", target).strip()
            if not field:
                raise ValueError(f"Missing input field in step {idx}")
            key = to_camel_case(field)
            selector = quote(f"input[name='{key}'], #{key}")
            add("enter" + to_pascal_case(key), f"await this.page.locator({selector}).fill(value);", value)
        elif verb in {"nhấp", "bấm", "click", "press", "tap"}:
            button = re.sub(r"(?i)\b(vào|nút|button|btn)\b", "", target).strip()
            label = value or button
            if not label:
                raise ValueError(f"Missing button label in step {idx}")
            action = f"await this.page.getByRole('button', {{ name: {quote(label)}, exact: true }}).click();"
            add("click" + to_pascal_case(button or f"button{idx}"), action)
        else:
            raise ValueError(f"Unsupported step {idx}: {step}")

    expectations = tc_data.get("expectations") or []
    if not expectations:
        raise ValueError("At least one observable expected result is required")
    for exp in expectations:
        label = re.sub(r"(?i)\s+(?:is (?:visible|displayed)|hiển thị(?: thành công)?)\.?$", "", exp.strip())
        label = label.strip().strip("'\x22")
        if not label:
            raise ValueError("Empty expected result")
        add("verify" + to_pascal_case(label),
            f"await expect(this.page.getByText({quote(label)}, {{ exact: true }})).toBeVisible();")

    base_import = "import { BasePage } from './BasePage';\n" if use_base else ""
    parent = " extends BasePage" if use_base else ""
    constructor = "" if use_base else "    constructor(readonly page: Page) {}\n"
    imports = "expect" if use_base else "expect, Page"
    page = f"""import {{ {imports} }} from '@playwright/test';
{base_import}
export class {name}{parent} {{
{constructor}
    async navigate(): Promise<void> {{
        await this.page.goto('/');
    }}

{chr(10).join(methods)}
}}
"""
    spec = f"""import {{ test }} from '@playwright/test';
import {{ {name} }} from '../pages/{name}';

test({quote(title)}, async ({{ page }}) => {{
    const {instance} = new {name}(page);
    await {instance}.navigate();
{chr(10).join(calls)}
}});
"""
    return page, f"{name}.ts", spec, f"{name[:-4].lower()}.spec.ts"


def transpile_file(input_file: str, out_dir: str = ".") -> Dict[str, str]:
    root = Path(out_dir)
    data = parse_markdown_testcase(Path(input_file).read_text(encoding="utf-8"))
    page, pname, spec, sname = transpile_to_playwright_ts(data, use_base=(root / "pages/BasePage.ts").is_file())
    artifacts = [(root / "pages" / pname, page), (root / "tests" / sname, spec)]
    created = []
    try:
        for path, content in artifacts:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("x", encoding="utf-8") as stream:
                created.append(path)
                stream.write(content)
    except OSError:
        for path in created:
            path.unlink()
        raise
    return {"page_path": str(artifacts[0][0]), "spec_path": str(artifacts[1][0]), "title": data["title"]}


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate a Playwright page and workflow spec")
    parser.add_argument("input_file")
    parser.add_argument("--out", "-o", default=".")
    parser.add_argument("--print", action="store_true", help="Preview without writing files")
    args = parser.parse_args()
    try:
        if args.print:
            data = parse_markdown_testcase(Path(args.input_file).read_text(encoding="utf-8"))
            page, pname, spec, sname = transpile_to_playwright_ts(data, use_base=(Path(args.out) / "pages/BasePage.ts").is_file())
            print(f"=== {pname} ===\n{page}\n=== {sname} ===\n{spec}")
        else:
            result = transpile_file(args.input_file, args.out)
            print(f"Generated {result['page_path']} and {result['spec_path']}")
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Error: {exc}\n")


if __name__ == "__main__":
    main()
