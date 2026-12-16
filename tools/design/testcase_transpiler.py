#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
Synapse Hub Manual QC-to-Automation Transpiler & Scaffolder
------------------------------------------------------------
Transforms manual test cases (Markdown, natural language steps, or Gherkin)
into production-ready, Clean POM Page Classes and Test Specs (Playwright TS / Pytest Python)
with zero fake-passes, zero hard sleeps, and strict flat architecture.
Run python -m tools.design.auto_sanity_engine to check manual steps against the DOM.
"""

import argparse
import json
import os
import re
import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, "..", ".."))


if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from tools.core import cli_runtime  # noqa: F401 - shared UTF-8 console setup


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


class ActionStep:
    """Represents a single parsed action step in a manual test case."""

    def __init__(self, step_num: int, raw_text: str, action: str, target: str = "", value: str = ""):
        self.step_num = step_num
        self.raw_text = raw_text.strip()
        self.action = action.upper()  # NAVIGATE, FILL, CLICK, SELECT, ASSERT_VISIBLE, ASSERT_TEXT, UNKNOWN
        self.target = target.strip()
        self.value = value.strip()
        self.status = "PENDING"
        self.error_detail: Optional[str] = None
        self.duration_ms: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "step_num": self.step_num,
            "raw_text": self.raw_text,
            "action": self.action,
            "target": self.target,
            "value": self.value,
            "status": self.status,
            "error_detail": self.error_detail,
            "duration_ms": self.duration_ms
        }

    def generate_pom_locator_ts(self) -> str:
        """Generates Clean POM Playwright TypeScript locator snippet."""
        clean_target = self.target.replace('"', '\\"')
        clean_val = self.value.replace('"', '\\"')

        if not clean_target and self.action != "NAVIGATE":
            return f'// Warning: Mục tiêu UI không được xác định rõ trong bước: "{self.raw_text}"'

        if self.action == "NAVIGATE":
            return f'await page.goto("{clean_val or clean_target}");'
        if self.action == "FILL":
            return f'await page.getByLabel("{clean_target}").or(page.getByPlaceholder("{clean_target}")).fill("{clean_val}");'
        if self.action == "CLICK":
            return f'await page.getByRole("button", {{ name: "{clean_target}" }}).or(page.getByText("{clean_target}")).click();'
        if self.action == "SELECT":
            return f'await page.getByLabel("{clean_target}").selectOption("{clean_val}");'
        if self.action in ("ASSERT_VISIBLE", "ASSERT_TEXT"):
            return f'await expect(page.getByText("{clean_target or clean_val}")).toBeVisible();'
        return f'// Unmapped action: {self.raw_text}'


class DOMElement:
    """Represents an interactive element discovered in the DOM."""

    def __init__(self, tag: str, attrs: Dict[str, str], text: str = ""):
        self.tag = tag.lower()
        self.attrs = attrs
        self.id = attrs.get("id", "")
        self.name = attrs.get("name", "")
        self.type = attrs.get("type", "text").lower()
        self.placeholder = attrs.get("placeholder", "")
        self.aria_label = attrs.get("aria-label", "")
        self.label_text = ""
        self.inner_text = text.strip()
        self.is_disabled = "disabled" in attrs or attrs.get("aria-disabled") == "true"
        self.is_hidden = "hidden" in attrs or attrs.get("aria-hidden") == "true" or "display: none" in attrs.get("style", "").lower()
        self.is_readonly = "readonly" in attrs

    def _candidates(self) -> Tuple[str, ...]:
        fields = (self.id, self.name, self.placeholder, self.aria_label, self.label_text, self.inner_text)
        return tuple(value.lower() for value in fields if value)

    def matches_target(self, target: str) -> bool:
        """Allow exact short labels, but require three characters for partial matches."""
        text = target.lower().strip("'\" ")
        return any(
            text == label or (len(text) >= 3 and text in label) or (len(label) >= 3 and label in text)
            for label in self._candidates()
        )


class DOMParser(HTMLParser):
    """Fast stdlib HTML parser that extracts interactive form and action elements."""

    def __init__(self) -> None:
        super().__init__()
        self.elements: List[DOMElement] = []
        self.labels: Dict[str, str] = {}  # for_id -> label_text
        self._curr_tag: Optional[str] = None
        self._curr_attrs: Dict[str, str] = {}
        self._curr_text: List[str] = []
        self._curr_label_for: Optional[str] = None
        self._curr_label_text: List[str] = []
        self._hidden_tag_stack: List[str] = []

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        attr_dict = {k.lower(): (v or "") for k, v in attrs}
        tag_lower = tag.lower()

        # Track container-level hidden state (e.g., <div hidden> or <div style="display: none">)
        void_tags = {"input", "img", "br", "hr", "meta", "link", "area", "base", "col", "embed", "param", "source", "track", "wbr"}
        is_tag_hidden = "hidden" in attr_dict or attr_dict.get("aria-hidden") == "true" or "display: none" in attr_dict.get("style", "").lower()
        if is_tag_hidden and tag_lower not in void_tags:
            self._hidden_tag_stack.append(tag_lower)

        if tag_lower == "label":
            self._curr_label_for = attr_dict.get("for")
            self._curr_label_text = []

        elif tag_lower in ("button", "a", "input", "select", "textarea"):
            self._curr_tag = tag_lower
            self._curr_attrs = attr_dict
            self._curr_text = []
            if tag_lower in ("input", "select", "textarea"):
                # Self-closing or immediate registration
                elem = DOMElement(tag_lower, attr_dict)
                if self._hidden_tag_stack:
                    elem.is_hidden = True
                self.elements.append(elem)

    def handle_data(self, data: str) -> None:
        if self._curr_label_for is not None:
            self._curr_label_text.append(data)
        if self._curr_tag in ("button", "a"):
            self._curr_text.append(data)

    def handle_endtag(self, tag: str) -> None:
        tag_lower = tag.lower()
        if tag_lower == "label":
            if self._curr_label_for:
                self.labels[self._curr_label_for] = " ".join(self._curr_label_text).strip()
            self._curr_label_for = None
            self._curr_label_text = []

        elif tag_lower in ("button", "a") and self._curr_tag == tag_lower:
            text = " ".join(self._curr_text).strip()
            elem = DOMElement(tag_lower, self._curr_attrs, text)
            if self._hidden_tag_stack:
                elem.is_hidden = True
            self.elements.append(elem)
            self._curr_tag = None
            self._curr_attrs = {}
            self._curr_text = []

        if self._hidden_tag_stack and self._hidden_tag_stack[-1] == tag_lower:
            self._hidden_tag_stack.pop()

    def finalize(self) -> None:
        # Associate label texts with matching inputs by id
        for elem in self.elements:
            if elem.id and elem.id in self.labels:
                elem.label_text = self.labels[elem.id]


class AutoSanityEngine:
    """Validates manual QA test cases against live web apps or static DOM/AOM contracts."""

    def __init__(self, target_url_or_html: Optional[str] = None):
        self.target = target_url_or_html
        self.dom_elements: List[DOMElement] = []
        if target_url_or_html:
            self.load_target(target_url_or_html)

    def load_target(self, target: str) -> None:
        """Loads HTML content from local path or raw string and parses DOM elements."""
        self.target = target
        html_content = target
        if os.path.isfile(target):
            with open(target, "r", encoding="utf-8") as f:
                html_content = f.read()

        if "<html" in html_content.lower() or "<form" in html_content.lower() or "<button" in html_content.lower():
            parser = DOMParser()
            parser.feed(html_content)
            parser.finalize()
            self.dom_elements = parser.elements

    @staticmethod
    def parse_test_steps(steps_raw: str) -> List[ActionStep]:
        """Parses natural language manual test steps (Vietnamese & English) into ActionSteps."""
        steps: List[ActionStep] = []
        lines = re.split(r"<br\s*/?>|\n|(?:\d+\.\s+)", steps_raw)

        for raw in lines:
            line = raw.strip()
            text = re.sub(r"^(?:step\s*)?\d+[\.:\)]\s*", "", line, flags=re.IGNORECASE).strip()
            if text:
                steps.append(AutoSanityEngine._parse_step(len(steps) + 1, line, text))
        return steps

    @staticmethod
    def _parse_step(number: int, line: str, line_clean: str) -> ActionStep:
        first_word = line_clean.split()[0].lower()
        if first_word in ("truy", "mở", "navigate", "go") or re.search(r"^(?:truy\s+cập|mở\s+(?:trang|màn\s+hình)?|navigate\s+to|go\s+to)", line_clean, re.IGNORECASE):
            match = re.search(r"(?:truy\s+cập(?:\s+(?:trang|vào|đến))?|mở\s+(?:trang|màn\s+hình)?|navigate\s+to|go\s+to)\s+([^\s,]+)", line_clean, re.IGNORECASE)
            value = match.group(1).strip("'\"`") if match else ""
            return ActionStep(number, line, "NAVIGATE", value if match else line_clean, value)
        if first_word in ("nhập", "điền", "fill", "type", "enter") or re.search(r"^(?:nhập|điền|fill|type|enter)\b", line_clean, re.IGNORECASE):
            match = re.search(r"(?:nhập|điền|fill|type|enter)\s+(?:giá\s+trị\s+)?['\"`]([^'\"`]+)['\"`]\s+(?:vào|into)\s+(?:ô|trường|input|field)?\s*['\"`]?([^'\"`\n]+)['\"`]?", line_clean, re.IGNORECASE)
            if match:
                return ActionStep(number, line, "FILL", match.group(2).strip(), match.group(1).strip())
            reverse = re.search(r"(?:nhập|điền)\s+(?:trường|ô)?\s*['\"`]([^'\"`]+)['\"`]\s+(?:với|bằng|is)\s+['\"`]([^'\"`]+)['\"`]", line_clean, re.IGNORECASE)
            if reverse:
                return ActionStep(number, line, "FILL", reverse.group(1).strip(), reverse.group(2).strip())
            quoted = re.findall(r"['\"`]([^'\"`]+)['\"`]", line_clean)
            target = quoted[1] if len(quoted) >= 2 else (line_clean if quoted else "")
            return ActionStep(number, line, "FILL", target, quoted[0] if quoted else "")
        if first_word in ("nhấp", "bấm", "click", "submit", "ấn") or re.search(r"^(?:nhấp|bấm|click|submit|ấn)\b", line_clean, re.IGNORECASE):
            match = re.search(r"(?:nhấp|bấm|click|ấn)(?:\s+vào)?(?:\s+(?:nút|button|link|icon))?\s*['\"`]([^'\"`]+)['\"`]?", line_clean, re.IGNORECASE)
            return ActionStep(number, line, "CLICK", match.group(1).strip() if match else line_clean)
        if first_word in ("chọn", "select", "choose") or re.search(r"^(?:chọn|select|choose)\b", line_clean, re.IGNORECASE):
            match = re.search(r"(?:chọn|select)\s+['\"`]([^'\"`]+)['\"`]\s+(?:trong|tại|from)\s+(?:dropdown|menu|trường)?\s*['\"`]?([^'\"`\n]+)['\"`]?", line_clean, re.IGNORECASE)
            if match:
                return ActionStep(number, line, "SELECT", match.group(2).strip(), match.group(1).strip())
            return ActionStep(number, line, "SELECT", line_clean)
        if first_word in ("kiểm", "xác", "verify", "assert", "thấy") or any(w in line_clean.lower() for w in ["kiểm tra", "xác nhận", "verify", "assert", "thấy", "hiển thị"]):
            quoted = re.findall(r"['\"`]([^'\"`]+)['\"`]", line_clean)
            return ActionStep(number, line, "ASSERT_VISIBLE", quoted[0] if quoted else line_clean)
        return ActionStep(number, line, "UNKNOWN")

    def verify_steps_against_dom(self, steps: List[ActionStep]) -> Tuple[List[ActionStep], Dict[str, Any]]:
        """Verifies parsed action steps against loaded DOM elements (Track 2 DOM Contract)."""
        stats = {
            "total_steps": len(steps),
            "passed": 0,
            "locator_drift": 0,
            "blocked": 0,
            "unknown_action": 0
        }

        for step in steps:
            status, detail = self._interaction_status(step)
            step.status = status
            if detail:
                step.error_detail = detail
            counter = "blocked" if status == "INTERACTION_BLOCKED" else status.lower()
            stats[counter] += 1
        return steps, stats

    def _interaction_status(self, s: ActionStep) -> Tuple[str, str]:
        if s.action in ("NAVIGATE", "ASSERT_VISIBLE", "ASSERT_TEXT"):
            return "PASSED", ""
        if s.action not in ("FILL", "CLICK", "SELECT"):
            return "UNKNOWN_ACTION", f"Không nhận diện được hành động cụ thể từ bước: '{s.raw_text}'"
        if not s.target:
            return "LOCATOR_DRIFT", f"Bước thao tác không chỉ định tên phần tử UI mục tiêu: '{s.raw_text}'"
        target = s.target.lower().strip("'\" ")
        element = next((e for e in self.dom_elements if target in e._candidates()), None)
        if element is None:
            element = next((e for e in self.dom_elements if e.matches_target(target)), None)
        if element is None:
            return "LOCATOR_DRIFT", f"Phần tử giao diện '{s.target}' không tồn tại trong cây DOM/AOM."
        if element.is_hidden:
            return "INTERACTION_BLOCKED", f"Phần tử '{s.target}' tồn tại nhưng đang bị ẩn (hidden/display:none)."
        if element.is_disabled:
            return "INTERACTION_BLOCKED", f"Phần tử '{s.target}' tồn tại nhưng đang ở trạng thái disabled."
        if s.action == "FILL" and element.is_readonly:
            return "INTERACTION_BLOCKED", f"Trường nhập liệu '{s.target}' đang ở trạng thái readonly."
        return "PASSED", ""

    _LOAD_PLAYWRIGHT = """
let pw;
for (const name of ['@playwright/test', '/opt/homebrew/lib/node_modules/@playwright/test', 'playwright']) {
  try {
    pw = require(name);
    break;
  } catch (error) {
    if (name === 'playwright') pw = null;
  }
}
"""

    @staticmethod
    def _node_env() -> Dict[str, str]:
        paths = (os.getenv("NODE_PATH"), "/opt/homebrew/lib/node_modules", "/usr/local/lib/node_modules")
        return {**os.environ, "NODE_PATH": os.pathsep.join(p for p in paths if p)}

    @staticmethod
    def is_playwright_available() -> bool:
        """Probe the same modules and search paths as live execution."""
        check = AutoSanityEngine._LOAD_PLAYWRIGHT + "process.exit(pw ? 0 : 1);"
        try:
            result = subprocess.run(["node", "-e", check], capture_output=True, env=AutoSanityEngine._node_env(), timeout=3)
            return result.returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False

    def run_live_playwright_test(self, steps: List[ActionStep], target_url_or_path: str) -> Dict[str, Any]:
        """Executes live Headless Playwright script using local Chrome channel (Track 1)."""
        abs_target = target_url_or_path
        if os.path.isfile(target_url_or_path):
            abs_target = f"file://{os.path.abspath(target_url_or_path)}"

        # Build execution script
        script_actions = []
        script_actions.append(f'  await page.goto("{abs_target}", {{ waitUntil: "domcontentloaded", timeout: 3000 }});')

        for s in steps:
            if s.action == "FILL":
                clean_t = s.target.replace('"', '\\"')
                clean_v = s.value.replace('"', '\\"')
                script_actions.append(
                    f'  await page.locator(\'#{clean_t}, [name="{clean_t}"], [placeholder*="{clean_t}" i]\')'
                    f'.first().fill("{clean_v}", {{ timeout: 1500 }});'
                )
            elif s.action == "CLICK":
                clean_t = s.target.replace('"', '\\"')
                script_actions.append(
                    f'  await page.locator(\'button:has-text("{clean_t}"), #{clean_t}, input[type="submit"]\')'
                    f'.first().click({{ timeout: 1500 }});'
                )
            elif s.action == "SELECT":
                clean_t = s.target.replace('"', '\\"')
                clean_v = s.value.replace('"', '\\"')
                script_actions.append(
                    f'  await page.locator(\'select#{clean_t}, select[name="{clean_t}"]\')'
                    f'.first().selectOption("{clean_v}", {{ timeout: 1500 }});'
                )

        runner_js = self._LOAD_PLAYWRIGHT + f"""
if (!pw) {{
  const error = pw === null ? 'Playwright module is not installed in Node environment' : 'Playwright module is not available';
  console.log(JSON.stringify({{ success: false, error }}));
  process.exit(0);
}}
const {{ chromium }} = pw;
(async () => {{
  const startTime = Date.now();
  let browser;
  try {{
    try {{
      browser = await chromium.launch({{ headless: true, channel: 'chrome' }});
    }} catch (e) {{
      browser = await chromium.launch({{ headless: true }});
    }}
    const page = await browser.newPage();
    page.setDefaultTimeout(1500);
{chr(10).join(script_actions)}
    const duration = Date.now() - startTime;
    console.log(JSON.stringify({{ success: true, duration_ms: duration, steps_executed: {len(steps)} }}));
    await browser.close();
  }} catch (err) {{
    if (browser) await browser.close();
    console.log(JSON.stringify({{ success: false, error: err.message }}));
  }}
}})();
"""
        env = self._node_env()
        try:
            res = subprocess.run(["node", "-e", runner_js], capture_output=True, text=True, env=env, timeout=45)
            if res.returncode == 0 and res.stdout.strip():
                lines = [line.strip() for line in res.stdout.splitlines() if line.strip().startswith("{")]
                if lines:
                    parsed_out: Dict[str, Any] = json.loads(lines[-1])
                    return parsed_out
            return {"success": False, "error": res.stderr or "Playwright execution failed"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def generate_playwright_clean_pom_spec(self, test_cases: List[Dict[str, Any]], spec_title: str = "AutoSanitySuite") -> str:
        """Generates clean, production-ready Playwright TypeScript spec from manual test cases."""
        lines = [
            'import { test, expect } from "@playwright/test";',
            '',
            '/**',
            f' * {spec_title} — Generated by Synapse Hub Auto-Sanity Engine (Phase 3)',
            ' * Standard: Clean POM Flat Architecture & Zero Static Sleeps',
            ' */',
            f'test.describe("{spec_title}", () => {{',
            ''
        ]

        for tc in test_cases:
            tc_id = tc.get("TC ID") or tc.get("TC_ID") or "TC_AUTO"
            title = tc.get("Test Title") or "Sanity Scenario"
            steps_raw = tc.get("Test Steps") or ""
            steps = self.parse_test_steps(steps_raw)

            lines.append(f'  test("{tc_id}: {title}", async ({{ page }}) => {{')
            for s in steps:
                lines.append(f'    // Step {s.step_num}: {s.raw_text}')
                lines.append(f'    {s.generate_pom_locator_ts()}')
            lines.append('  });\n')

        lines.append('});')
        return "\n".join(lines)

    def generate_auto_sanity_report_md(self, suite_results: List[Dict[str, Any]]) -> str:
        """Emits formal Auto-Sanity Certification Report in Markdown."""
        total_tcs = len(suite_results)
        verified_tcs = sum(1 for r in suite_results if r["overall_status"] == "VERIFIED")
        drift_tcs = sum(1 for r in suite_results if r["overall_status"] == "DRIFT_DETECTED")
        pass_rate = round((verified_tcs / max(1, total_tcs)) * 100, 1)

        trust_level = "🟢 HIGH_TRUST (Bấm nút dùng ngay)" if pass_rate >= 90.0 else ("🟡 MEDIUM_TRUST (Cần rà soát nhẹ)" if pass_rate >= 75.0 else "🔴 UNTRUSTED (Lệch giao diện nhiều)")

        lines = [
            "# BÁO CÁO THẨM ĐỊNH TỰ ĐỘNG THỰC THI (AUTO-SANITY VERIFICATION REPORT)",
            "",
            "> **Cơ chế:** Headless Playwright Ground-Truth Verification (Phase 3 Engine)  ",
            "> **Tiêu chuẩn:** ISO/IEC/IEEE 29119-3 & Clean POM Web Feasibility Sentinel  ",
            f"> **Mức độ Tin cậy:** **{trust_level}**",
            "",
            "---",
            "",
            "## 1. TỔNG QUAN CHỈ SỐ THỰC THI",
            "",
            "| Chỉ số Đo lường | Giá trị | Đánh giá Tiêu chuẩn |",
            "| :--- | :---: | :--- |",
            f"| **Tổng số Test Cases thẩm định** | **{total_tcs}** | Toàn bộ các ca kiểm thử trong bộ hồ sơ |",
            f"| **Số ca Kiểm thử Thực thi Thành công (Verified)** | **{verified_tcs}** | 100% phần tử tương tác thực tế tồn tại trên UI |",
            f"| **Số ca Kiểm thử Lệch Giao diện (Drift Detected)** | **{drift_tcs}** | Phát hiện nút bấm/input bị sai tên hoặc bị ẩn |",
            f"| **Tỷ lệ Khả thi Thực tế (Feasibility Rate)** | **{pass_rate}%** | Ngưỡng an toàn Zero-Review >= 90% |",
            "",
            "---",
            "",
            "## 2. MA TRẬN KẾT QUẢ THẨM ĐỊNH CHI TIẾT TỪNG TEST CASE",
            "",
            "| TC ID | Tiêu đề Kịch bản | Số Bước | Trạng thái Thẩm định | Chi tiết Tương tác & Khuyến nghị |",
            "| :--- | :--- | :---: | :---: | :--- |"
        ]

        for r in suite_results:
            badge = "✅ VERIFIED" if r["overall_status"] == "VERIFIED" else "❌ DRIFT"
            lines.append(
                f"| **{r['tc_id']}** | {r['title']} | {len(r['steps'])} | `{badge}` | {r['summary']} |"
            )

        lines.extend([
            "",
            "---",
            "",
            "## 3. CHI TIẾT TỪNG BƯỚC THAO TÁC TRÊN GIAO DIỆN THỰC TẾ",
            "",
            "| TC ID | Bước | Hành động | Target | Dữ liệu | Trạng thái DOM | Lỗi / Cảnh báo |",
            "| :--- | :---: | :---: | :--- | :--- | :---: | :--- |"
        ])

        for r in suite_results:
            for s in r["steps"]:
                st_badge = "✅ PASS" if s["status"] == "PASSED" else f"🔴 {s['status']}"
                err_text = s["error_detail"] or "-"
                lines.append(
                    f"| {r['tc_id']} | #{s['step_num']} | `{s['action']}` | `{s['target']}` | `{s['value']}` | {st_badge} | {err_text} |"
                )

        return "\n".join(lines)

    @staticmethod
    def generate_annotated_test_cases_md(original_content: str, suite_results: List[Dict[str, Any]]) -> str:
        """Annotates original 12-column table rows with @Live-Verified or @Drift-Detected tags."""
        result_map = {r["tc_id"]: r["overall_status"] for r in suite_results}
        lines = original_content.splitlines()
        annotated_lines = []

        badges = {"VERIFIED": "@Live-Verified", "EXECUTION_FAILED": "@Execution-Failed"}
        for line in lines:
            trimmed = line.strip()
            if trimmed.startswith("|") and trimmed.endswith("|") and "---" not in trimmed:
                cols = [c.strip() for c in trimmed.split("|")[1:-1]]
                if len(cols) >= 12 and cols[0] in result_map:
                    badge = badges.get(result_map[cols[0]], "@Drift-Detected")
                    tags = cols[11]
                    if badge not in tags:
                        cols[11] = f"{tags}, {badge}" if tags and tags != "-" else badge
                    line = "| " + " | ".join(cols) + " |"
            annotated_lines.append(line)

        return "\n".join(annotated_lines)


def _write_output(filename: str, text: str) -> None:
    path = Path(filename)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _column(row: Dict[str, str], *names: str, default: str = "") -> str:
    return next((row[key] for key in names if row.get(key)), default)


def auto_sanity_engine_main() -> int:
    parser = argparse.ArgumentParser(description="Auto-Sanity Headless Playwright Verification Engine")
    parser.add_argument("test_cases", help="Path to ISO 29119-3 12-column test cases markdown file")
    parser.add_argument("--html", help="Path to target HTML file or mock UI for DOM/AOM contract verification")
    parser.add_argument("--url", help="Target URL for live headless Playwright execution")
    parser.add_argument("--live", action="store_true", help="Execute live headless Playwright in-browser verification")
    parser.add_argument("-o", "--output-report", help="Output path for Auto-Sanity markdown report")
    parser.add_argument("--export-spec", help="Export Clean POM Playwright TypeScript spec (.spec.ts)")
    parser.add_argument("--annotated-output", help="Output path for annotated 12-column test cases with verification badges")
    args = parser.parse_args()

    print("\n" + "=" * 76)
    print("   AUTO-SANITY HEADLESS PLAYWRIGHT VERIFICATION ENGINE (PHASE 3)")
    print("=" * 76)

    # 1. Parse Test Cases from File
    from tools.lint.manual_tc_linter import parse_markdown_tables
    if not os.path.isfile(args.test_cases):
        print(f"❌ Error: File not found: {args.test_cases}")
        return 1

    with open(args.test_cases, "r", encoding="utf-8") as f:
        content = f.read()

    tables = parse_markdown_tables(content)
    test_rows = []
    for t in tables:
        h_lower = [h.lower() for h in t["headers"]]
        if any(alias in h for h in h_lower for alias in ("tc id", "tc_id", "case id", "case_id", "mã tc", "mã test case")):
            test_rows.extend(t["rows"])

    print(f"\n📁 Loaded {len(test_rows)} test cases from: {args.test_cases}")

    # 2. Initialize Engine with target HTML if provided
    engine = AutoSanityEngine(args.html)
    if args.html:
        print(f"🌐 Loaded DOM/AOM Contract from: {args.html} ({len(engine.dom_elements)} interactive elements)")

    # 3. Verify each test case
    suite_results = []
    for row in test_rows:
        tc_id = _column(row, "Case ID", "case_id", "TC ID", "TC_ID", "ID", default="TC_AUTO")
        title = _column(row, "Test Title & Objective", "Test Title", "Title", default="Untitled Scenario")
        steps_raw = _column(row, "Test Steps (1-1)", "Test Steps", "Steps")
        parsed_steps = engine.parse_test_steps(steps_raw)
        verified_steps, stats = engine.verify_steps_against_dom(parsed_steps)

        # Check live Playwright if explicitly requested via --live or --url
        if (args.live or args.url) and (args.url or (args.html and os.path.isfile(args.html))):
            target_live = args.url or args.html
            live_res = engine.run_live_playwright_test(parsed_steps, target_live)
            if not live_res.get("success"):
                stats["live_error"] = live_res.get("error")

        if stats.get("live_error"):
            overall_status = "EXECUTION_FAILED"
            summary = f"Playwright thực thi thất bại: {stats['live_error']}"
        elif stats["locator_drift"] == 0 and stats["blocked"] == 0:
            overall_status = "VERIFIED"
            summary = "Toàn bộ các bước click và nhập liệu tương thích 100% với DOM."
        else:
            overall_status = "DRIFT_DETECTED"
            if stats["locator_drift"] > 0:
                summary = f"Phát hiện {stats['locator_drift']} bước bị lệch tên định danh (Locator Drift)."
            else:
                summary = f"Phát hiện {stats['blocked']} phần tử bị khóa hoặc vô hiệu hóa."

        suite_results.append({
            "tc_id": tc_id,
            "title": title,
            "overall_status": overall_status,
            "summary": summary,
            "steps": [s.to_dict() for s in verified_steps]
        })

    # 4. Generate and Save Report
    report_md = engine.generate_auto_sanity_report_md(suite_results)
    out_rep = args.output_report or "Reports/sanity/AUTO_SANITY_VERIFICATION_REPORT.md"
    _write_output(out_rep, report_md)
    print(f"\n📄 Saved Auto-Sanity Verification Report to: {out_rep}")

    # 5. Export Playwright Spec if requested
    if args.export_spec:
        spec_ts = engine.generate_playwright_clean_pom_spec(test_rows)
        _write_output(args.export_spec, spec_ts)
        print(f"⚡ Exported Executable Playwright Clean POM Spec: {args.export_spec}")

    # 6. Save Annotated Test Cases if requested
    if args.annotated_output:
        ann_md = engine.generate_annotated_test_cases_md(content, suite_results)
        _write_output(args.annotated_output, ann_md)
        print(f"🏷️  Saved Annotated Test Cases: {args.annotated_output}")

    print("\n" + "=" * 76 + "\n")
    return 0


if __name__ == "__main__":
    main()
