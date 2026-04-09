#!/usr/bin/env python3
"""
CORE Lint — Static Lint Check for AGENTS.md Structure
======================================================
Verifies that the CORE section in AGENTS.md meets structural requirements
for cross-model compatibility.

Usage:
    python3 core_lint.py [workspace_path]

This is a Markdown linter, not a live model test.
For live testing, use the prompts in references/TEST_PROMPTS.md.
"""

import os
import re
import sys

DEFAULT_WS = os.path.expanduser("~/.openclaw/workspace")

TOTAL_CHECKS = 15


def read_file(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return ""


def find_core_section(lines):
    """
    Find the CORE section header line index.
    Must match ^## (optional ⚡) CORE at line start.
    Rejects lines with 'NOT', 'deprecated', 'legacy', 'notes' nearby.
    """
    pattern = re.compile(r"^##\s*(?:⚡\s*)?CORE\b", re.IGNORECASE)
    reject = re.compile(r"\b(NOT|deprecated|legacy|notes|review)\b", re.IGNORECASE)
    for i, line in enumerate(lines):
        if pattern.match(line) and not reject.search(line):
            return i
    return None


def find_core_end(lines, core_start):
    """Find where CORE section ends (next ## header that is not CORE)."""
    for i in range(core_start + 1, len(lines)):
        if lines[i].startswith("## ") and not re.match(r"^##\s*(?:⚡\s*)?CORE\b", lines[i], re.IGNORECASE):
            return i
    return len(lines)


def count_numbered_items(text):
    """Count numbered list items like '1. ...'."""
    return len(re.findall(r"^\s*\d+\.\s+\S", text, re.MULTILINE))


def count_table_data_rows(text):
    """Count pipe-table rows that are not headers or separator rows."""
    rows = 0
    for line in text.split("\n"):
        line = line.strip()
        if line.startswith("|") and not re.match(r"^\|[\s\-|:]+\|$", line):
            # Check it has actual content (not just header keywords)
            cells = [c.strip() for c in line.split("|")[1:-1]]
            if cells and any(c and c not in ("Task", "Script/Tool", "Script", "Tool", "Notes") for c in cells):
                rows += 1
    return rows


def count_bullets(text):
    """Count bullet list items."""
    return len(re.findall(r"^\s*[-•*]\s+\S", text, re.MULTILINE))


def extract_section(core_text, header_pattern):
    """Extract text under a ### subsection within CORE."""
    m = re.search(header_pattern, core_text, re.IGNORECASE | re.MULTILINE)
    if not m:
        return ""
    start = m.end()
    end_m = re.search(r"^###?\s+\S", core_text[start:], re.MULTILINE)
    if end_m:
        return core_text[start:start + end_m.start()]
    return core_text[start:]


PLACEHOLDER_PATTERN = re.compile(
    r"\[(?:ADD|YOUR|AGENT|USER|HANDLE|ID|LANGUAGE|TIMEZONE|PROJECT|TASK|SCRIPT)[^\]]*\]",
    re.IGNORECASE,
)


def has_real_content(text):
    """Reject obvious placeholders and empty sections."""
    stripped = text.strip()
    return bool(stripped) and not PLACEHOLDER_PATTERN.search(stripped)


def diff_core_vs_standalone(agents_core_text, core_md_text):
    """Compare CORE section in AGENTS.md vs standalone CORE.md. Return drift info.
    
    CORE.md may have its own preamble header (# CORE.md — ...) before the actual
    CORE content. We extract the CORE section from CORE.md the same way we do
    from AGENTS.md, or fall back to finding the ## CORE header within it.
    """
    def extract_core_content(text):
        """Extract lines starting from ## CORE header (or ### Identity as fallback)."""
        lines = text.split("\n")
        # Try to find ## CORE header
        for i, line in enumerate(lines):
            if re.match(r"^##\s*(?:⚡\s*)?CORE\b", line, re.IGNORECASE):
                return "\n".join(lines[i:])
        # Fallback: find ### Identity
        for i, line in enumerate(lines):
            if re.match(r"^###?\s*Identity", line, re.IGNORECASE):
                return "\n".join(lines[i:])
        return text
    
    def normalize(text):
        lines = [l.strip() for l in text.strip().split("\n") if l.strip()]
        return "\n".join(lines)
    
    a = normalize(extract_core_content(agents_core_text))
    b = normalize(extract_core_content(core_md_text))
    
    if a == b:
        return None  # No drift
    
    # Count differing lines
    a_lines = a.split("\n")
    b_lines = b.split("\n")
    diffs = 0
    max_lines = max(len(a_lines), len(b_lines))
    for i in range(max_lines):
        la = a_lines[i] if i < len(a_lines) else ""
        lb = b_lines[i] if i < len(b_lines) else ""
        if la != lb:
            diffs += 1
    
    return f"{diffs} lines differ between AGENTS.md CORE and CORE.md"


def check_core_structure(workspace_path):
    """Verify CORE section in AGENTS.md meets requirements."""
    agents = read_file(os.path.join(workspace_path, "AGENTS.md"))
    core_md = read_file(os.path.join(workspace_path, "CORE.md"))
    
    results = []
    lines = agents.split("\n") if agents else []
    
    # Check 1: CORE section exists in AGENTS.md
    core_start = find_core_section(lines)
    if core_start is not None:
        results.append(("CORE section exists in AGENTS.md", True, ""))
    else:
        results.append(("CORE section exists in AGENTS.md", False,
                        "Add CORE section at the TOP of AGENTS.md. Run generate_core.py"))
    
    # Check 2: CORE is near the top (within first 10 lines)
    if core_start is not None and core_start < 10:
        results.append(("CORE section is near the top", True, f"Line {core_start + 1}"))
    elif core_start is not None:
        results.append(("CORE section is near the top", False,
                        f"CORE is at line {core_start + 1}. Move it to within first 10 lines."))
    else:
        results.append(("CORE section is near the top", False, "CORE section not found"))
    
    # Determine CORE boundaries
    if core_start is not None:
        core_end = find_core_end(lines, core_start)
        core_size = core_end - core_start
        core_text = "\n".join(lines[core_start:core_end])
    else:
        core_end = 0
        core_size = 0
        core_text = ""
    
    # Check 3: CORE size ≤ 60 lines (always run, fail if no CORE)
    if core_start is None:
        results.append(("CORE ≤ 60 lines", False, "No CORE section found"))
    elif core_size <= 60:
        results.append(("CORE ≤ 60 lines", True, f"{core_size} lines"))
    else:
        results.append(("CORE ≤ 60 lines", False,
                       f"{core_size} lines — trim to ≤60 for better cross-model compliance"))
    
    # Check 4-8: Required components with content validation
    # 4: Identity section with name and user lines
    identity_text = extract_section(core_text, r"^###?\s*Identity")
    has_name = bool(re.search(r"\*\*Name:\*\*\s*\S", identity_text))
    has_user = bool(re.search(r"\*\*User:\*\*\s*\S", identity_text))
    if identity_text.strip() and has_name and has_user and has_real_content(identity_text):
        results.append(("Has Identity section (with name + user)", True, ""))
    elif identity_text.strip():
        results.append(("Has Identity section (with name + user)", False,
                       "Identity section exists but is missing real Name/User content"))
    else:
        results.append(("Has Identity section (with name + user)", False,
                       "Add Identity section to CORE with Name and User"))
    
    # 5: Rules section with ≥5 numbered items
    rules_text = extract_section(core_text, r"^###?\s*(?:\d+\s+)?Rules")
    rule_count = count_numbered_items(rules_text)
    if rule_count >= 5 and has_real_content(rules_text):
        results.append(("Has Rules section (≥5 numbered rules)", True, f"{rule_count} rules"))
    elif rules_text.strip():
        results.append(("Has Rules section (≥5 numbered rules)", False,
                       f"Only {rule_count} numbered rules found — need ≥5"))
    else:
        results.append(("Has Rules section (≥5 numbered rules)", False,
                       "Add Rules section to CORE"))
    
    # 6: Scripts table with ≥1 data row
    scripts_text = extract_section(core_text, r"^###?\s*(?:Key\s+)?Scripts")
    data_rows = count_table_data_rows(scripts_text)
    if data_rows >= 1 and has_real_content(scripts_text):
        results.append(("Has Scripts table (≥1 data row)", True, f"{data_rows} scripts"))
    elif scripts_text.strip():
        results.append(("Has Scripts table (≥1 data row)", False,
                       "Scripts section exists but has no real data rows"))
    else:
        results.append(("Has Scripts table (≥1 data row)", False,
                       "Add Key Scripts table to CORE"))
    
    # 7: Projects with ≥1 bullet
    projects_text = extract_section(core_text, r"^###?\s*Current\s*Projects")
    project_bullets = count_bullets(projects_text)
    if project_bullets >= 1 and has_real_content(projects_text):
        results.append(("Has Current Projects (≥1 bullet)", True, f"{project_bullets} projects"))
    elif projects_text.strip():
        results.append(("Has Current Projects (≥1 bullet)", False,
                       "Projects section exists but has no real bullet items"))
    else:
        results.append(("Has Current Projects (≥1 bullet)", False,
                       "Add Current Projects section to CORE"))
    
    # 8: Response Style with ≥1 bullet
    style_text = extract_section(core_text, r"^###?\s*Response\s*Style")
    style_bullets = count_bullets(style_text)
    if style_bullets >= 1 and has_real_content(style_text):
        results.append(("Has Response Style (≥1 bullet)", True, f"{style_bullets} style rules"))
    elif style_text.strip():
        results.append(("Has Response Style (≥1 bullet)", False,
                       "Style section exists but has no bullet items"))
    else:
        results.append(("Has Response Style (≥1 bullet)", False,
                       "Add Response Style section to CORE"))
    
    # Checks 9-14: Key rules present in CORE
    key_rules = [
        ("Rule: Act immediately / use tools", r"ACT\s+IMMEDIATELY|ACT.*DON.*ANNOUNCE|call.*tool.*immediately|never.*narrate.*intent"),
        ("Rule: Verify results", r"VERIFY\s+RESULTS|verify.*different\s+method|check.*different.*method"),
        ("Rule: Retry on failure", r"RETRY|retry.*fail|different\s+approach.*fail|3\s+attempts"),
        ("Rule: No data leaks", r"NO.*PRIVATE.*DATA|no.*API.*key.*password|no.*password.*group"),
        ("Rule: NO_REPLY format", r"NO_REPLY.*entire|ONLY.*NO_REPLY|reply\s+ONLY.*NO_REPLY"),
        ("Rule: HEARTBEAT_OK format", r"HEARTBEAT_OK.*entire|ONLY.*HEARTBEAT_OK"),
    ]
    for name, pattern in key_rules:
        if core_text and re.search(pattern, core_text, re.IGNORECASE):
            results.append((name, True, ""))
        else:
            results.append((name, False, f"Missing from CORE rules section"))
    
    # Check 15: CORE.md standalone exists + drift detection (H7)
    if core_md.strip():
        if core_text:
            drift = diff_core_vs_standalone(core_text, core_md)
            if drift:
                results.append(("CORE.md standalone exists (in sync)", False,
                              f"CORE.md exists but drifted: {drift}"))
            else:
                results.append(("CORE.md standalone exists (in sync)", True, ""))
        else:
            results.append(("CORE.md standalone exists (in sync)", True,
                          "CORE.md exists (no AGENTS.md CORE to compare)"))
    else:
        results.append(("CORE.md standalone exists (in sync)", False,
                        "Create CORE.md as a mirror for isolated sessions"))
    
    return results


def main():
    ws = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_WS
    ws = os.path.expanduser(ws)
    
    if not os.path.isdir(ws):
        print(f"❌ Workspace not found: {ws}")
        sys.exit(1)
    
    print(f"🧪 CORE Lint Check — {ws}\n")
    
    results = check_core_structure(ws)
    
    passed = sum(1 for _, ok, _ in results if ok)
    total = len(results)
    
    for name, ok, note in results:
        icon = "✅" if ok else "❌"
        suffix = f" — {note}" if note else ""
        print(f"  {icon} {name}{suffix}")
    
    print(f"\n{'='*50}")
    print(f"Score: {passed}/{total}")
    
    if passed == total:
        print("✅ All checks passed. Your CORE structure looks solid.")
    elif passed >= total * 0.8:
        print("⚠️  Minor issues. Fix the ❌ items for best cross-model results.")
    else:
        print("❌ Significant gaps. Run generate_core.py to create a proper CORE section.")
    
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
