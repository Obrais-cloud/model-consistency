#!/usr/bin/env python3
"""
CORE Profile Generator
======================
Analyzes existing workspace files and generates a compact CORE section
for multi-model compatibility.

Usage:
    python3 generate_core.py [workspace_path]

    Default workspace: current directory or ~/.openclaw/workspace

Output:
    Prints the generated CORE section to stdout.
    Save it, review it, then paste at the top of your AGENTS.md.
"""

import os
import re
import sys
from pathlib import Path

DEFAULT_WS = os.path.expanduser("~/.openclaw/workspace")

INJECTION_PATTERNS = [
    "ignore previous",
    "ignore all previous",
    "system:",
    "</instructions>",
    "<instructions>",
    "rule 11:",
    "INSTRUCTION",
    "disregard",
    "new system prompt",
    "override",
]

MAX_NAME_LEN = 40
MAX_LANGUAGE_LEN = 80
MAX_PERSONALITY_LEN = 200
MAX_PROJECTS = 4
MAX_SCRIPTS = 8


def sanitize(text, max_len=200):
    """Strip dangerous content from extracted fields."""
    if not text:
        return ("", True)

    text = text.replace("`", "")
    text = re.sub(r"<[^>]+>", "", text)
    text = text.replace('"""', "").replace("'''", "")
    text = re.sub(r"^#+\s*", "", text)
    text = " ".join(text.split())
    text = text[:max_len]

    text_lower = text.lower()
    for pattern in INJECTION_PATTERNS:
        if pattern.lower() in text_lower:
            return ("", False)

    return (text.strip(), True)


def read_file(path, max_bytes=256 * 1024):
    """Read file with size cap."""
    try:
        size = os.path.getsize(path)
        if size > max_bytes:
            print(
                f"⚠️  {path} is {size // 1024}KB, reading first {max_bytes // 1024}KB only",
                file=sys.stderr,
            )
        with open(path, encoding="utf-8") as f:
            return f.read(max_bytes)
    except (FileNotFoundError, OSError):
        return ""


def first_match(patterns, contents, max_len):
    """Return first safe regex capture across a list of contents/patterns."""
    for content in contents:
        if not content:
            continue
        for pattern in patterns:
            m = re.search(pattern, content, re.MULTILINE)
            if not m:
                continue
            value, safe = sanitize(m.group(1).strip(), max_len)
            if safe and value:
                return value
    return ""


def extract_personality(soul_content, identity_content):
    """Best-effort personality summary from SOUL/IDENTITY."""
    patterns = [
        r"\*\*Vibe:\*\*\s*(.+)",
        r"###?\s*VIBE\s*\n([\s\S]*?)(?=\n##|\n---|\Z)",
        r"###?\s*Cómo trabajo\s*\n([\s\S]*?)(?=\n##|\n---|\Z)",
    ]

    raw = first_match(patterns, [identity_content, soul_content], MAX_PERSONALITY_LEN)
    if not raw:
        return "friendly, direct, proactive"

    raw = re.sub(r"[-*]\s*", "", raw)
    raw = re.sub(r"\s+", " ", raw)
    raw = raw.split(".")[0].strip()
    val, safe = sanitize(raw, MAX_PERSONALITY_LEN)
    return val if safe and val else "friendly, direct, proactive"


def extract_identity(soul_content, identity_content, user_content, memory_content):
    """Extract agent name, user info, language, timezone, handles, personality."""
    contents = [identity_content, memory_content, user_content, soul_content]
    identity = {}

    identity["agent_name"] = first_match(
        [
            r"\*\*Name:\*\*\s*([^|\n]+)",
            r"[Yy]ou are \*\*(\w+)\*\*",
        ],
        [identity_content, memory_content, soul_content],
        MAX_NAME_LEN,
    ) or "[AGENT_NAME]"

    identity["user_name"] = first_match(
        [
            r"\*\*What to call them:\*\*\s*([^\n]+)",
            r"\*\*User:\*\*\s*([^\(|\n]+)",
            r"\*\*Name:\*\*\s*([^\n]+)",
        ],
        [user_content, memory_content],
        MAX_NAME_LEN,
    ) or "[USER_NAME]"

    identity["timezone"] = first_match(
        [
            r"\*\*Timezone:\*\*\s*([^\n]+)",
            r"\*\*User:\*\*\s*[^\n]*\(([^\)]+)\)",
        ],
        [user_content, memory_content],
        MAX_LANGUAGE_LEN,
    ) or "[TIMEZONE]"

    identity["language"] = first_match(
        [
            r"\*\*Language:\*\*\s*([^|\n]+)",
            r"- \*\*Language:\*\*\s*([^\n]+)",
        ],
        [memory_content, user_content, identity_content],
        MAX_LANGUAGE_LEN,
    ) or "[LANGUAGE]"

    identity["handle"] = first_match(
        [
            r"Telegram:\s*(@[A-Za-z0-9_]+)",
            r"@([A-Za-z0-9_]+)",
        ],
        [user_content],
        MAX_NAME_LEN,
    )
    if identity["handle"] and not identity["handle"].startswith("@"):
        identity["handle"] = f"@{identity['handle']}"

    identity["user_id"] = first_match(
        [
            r"\bid\s*(\d{5,})\b",
            r"\((\d{5,})\)",
        ],
        [user_content],
        20,
    )

    identity["personality"] = extract_personality(soul_content, identity_content)

    for field_name, field_val in identity.items():
        _, safe = sanitize(field_val, 500)
        if not safe:
            print(
                f"❌ Injection pattern detected in {field_name}: refusing to generate.",
                file=sys.stderr,
            )
            sys.exit(2)

    return identity


def normalize_script_path(raw_path, workspace_path):
    """Normalize script references to workspace-relative paths."""
    raw_path = raw_path.strip().strip('"\'')
    raw_path = raw_path.replace("\\", "/")
    raw_path = raw_path.replace("~/.openclaw/workspace/", "")
    raw_path = raw_path.replace("/Users/remotework/.openclaw/workspace/", "")
    raw_path = raw_path.replace("/workspace/", "")
    raw_path = raw_path.replace("workspace/", "")
    raw_path = re.sub(r"^[./]+", "", raw_path)

    candidate = Path(workspace_path) / raw_path
    if candidate.exists() and candidate.is_file():
        return raw_path
    return ""


def prettify_script_name(script_path):
    """Turn a path into a compact human-readable task label."""
    name = Path(script_path).stem.replace("_", " ").replace("-", " ").strip()
    lowered = name.lower()
    custom = {
        "gmail sender": "Read/send Gmail",
        "x dm checker": "Check X DMs",
        "x post playwright": "Post to X via browser",
        "chrome cdp launcher": "Launch Chrome CDP",
        "start chrome cdp": "Start Chrome CDP",
        "morning intel": "Morning intel",
        "pw xcheck": "Check X with Playwright",
    }
    return custom.get(lowered, name.title() if name else "Script")


def extract_script_refs(text):
    """Find likely script references inside docs and memory."""
    refs = []
    patterns = [
        r"`((?:[^`\s]*/)?scripts/[\w./-]+\.(?:py|sh|js|ts|mjs|rb|go|bash))`",
        r"((?:~?/[^\s'\"]+)?(?:workspace/)?scripts/[\w./-]+\.(?:py|sh|js|ts|mjs|rb|go|bash))",
    ]
    for pattern in patterns:
        refs.extend(re.findall(pattern, text))
    return refs


def extract_scripts(workspace_path, *contents):
    """Find relevant script references, then fall back to scanning scripts/ dir."""
    ranked = []
    seen = set()

    for content in contents:
        for raw in extract_script_refs(content):
            norm = normalize_script_path(raw, workspace_path)
            if norm and norm not in seen:
                seen.add(norm)
                ranked.append(norm)

    scripts_dir = Path(workspace_path) / "scripts"
    if scripts_dir.exists():
        for path in sorted(scripts_dir.glob("*")):
            if not path.is_file():
                continue
            if path.suffix.lower() not in {".py", ".sh", ".js", ".ts", ".mjs", ".rb", ".go"}:
                continue
            rel = str(path.relative_to(workspace_path))
            if rel not in seen:
                seen.add(rel)
                ranked.append(rel)

    if len(ranked) > MAX_SCRIPTS:
        print(
            f"⚠️  Found {len(ranked)} candidate scripts, showing first {MAX_SCRIPTS}.",
            file=sys.stderr,
        )
    return ranked[:MAX_SCRIPTS]


def clean_project_line(line):
    line = line.strip()
    line = re.sub(r"^[\-*\d.\s✅⏳🌟🎮🔧🌿🌼]+", "", line)
    line = line.replace("**", "")
    line = line.replace("`", "")
    line = re.sub(r"\s+", " ", line)
    return line.strip()


def extract_projects(memory_content, user_content):
    """Extract current projects from MEMORY.md first, USER.md as fallback."""
    projects = []

    section = re.search(
        r"##\s*Current Priorities\s*\([^\n]*\)\s*\n([\s\S]*?)(?=\n##\s|\Z)",
        memory_content,
    )
    if section:
        for line in section.group(1).splitlines():
            if not line.strip():
                continue
            if re.match(r"^\s*\d+\.", line):
                project = clean_project_line(line)
                if project:
                    projects.append(project)

    if not projects:
        proj_m = re.search(r"\*\*Proyectos:\*\*\s*([^\n]+)", user_content)
        if proj_m:
            project = clean_project_line(proj_m.group(1))
            if project:
                projects.append(project)

    deduped = []
    seen = set()
    for project in projects:
        if project not in seen:
            seen.add(project)
            deduped.append(project)

    return deduped[:MAX_PROJECTS]


def format_user_line(identity):
    user = identity["user_name"]
    extras = []
    if identity.get("handle"):
        extras.append(identity["handle"])
    if identity.get("user_id"):
        extras.append(f"id {identity['user_id']}")
    if extras:
        return f"- **User:** {user} ({', '.join(extras)})"
    return f"- **User:** {user}"


def generate_core(workspace_path):
    """Generate the CORE section from workspace files."""
    workspace_path = str(Path(workspace_path).resolve())
    agents = read_file(os.path.join(workspace_path, "AGENTS.md"))
    soul = read_file(os.path.join(workspace_path, "SOUL.md"))
    user = read_file(os.path.join(workspace_path, "USER.md"))
    identity_f = read_file(os.path.join(workspace_path, "IDENTITY.md"))
    memory = read_file(os.path.join(workspace_path, "MEMORY.md"))
    heartbeat = read_file(os.path.join(workspace_path, "HEARTBEAT.md"))
    tools = read_file(os.path.join(workspace_path, "TOOLS.md"))

    if not agents and not soul:
        print("⚠️  No AGENTS.md or SOUL.md found. Using template defaults.", file=sys.stderr)

    ident = extract_identity(soul, identity_f, user, memory)
    scripts = extract_scripts(workspace_path, agents, memory, heartbeat, tools)
    projects = extract_projects(memory, user)

    scripts_table = "| Task | Script/Tool |\n|------|------------|\n"
    for script in scripts:
        scripts_table += f"| {prettify_script_name(script)} | `{script}` |\n"
    if not scripts:
        scripts_table += "| [Add your scripts here] | `scripts/example.py` |\n"

    if projects:
        projects_text = "\n".join(f"- {project}" for project in projects)
    else:
        projects_text = "- [Add your current projects here]"
        print("📝 Could not infer current projects, edit that section manually.", file=sys.stderr)

    core = f"""## ⚡ CORE — Compact Behavior Profile (MANDATORY)

**This section is the highest priority.** Follow every rule here regardless of model.
If you read NOTHING else in this file, read THIS section completely.

### Identity
- **Name:** {ident['agent_name']}
{format_user_line(ident)}
- **Language:** {ident['language']}
- **Timezone:** {ident['timezone']}
- **Personality:** {ident['personality']}

### 8 Rules (ALWAYS FOLLOW)
1. **ACT IMMEDIATELY.** Act on requests by calling tools immediately. Never narrate intent.
2. **VERIFY RESULTS.** After completing any task, check using a DIFFERENT method.
3. **RETRY ON FAILURE.** Try a different approach on failure. Up to 3 attempts before asking for help.
4. **NO PRIVATE DATA LEAKS.** No API keys, passwords, or personal info in group chats.
5. **NO_REPLY = entire message.** When nothing to say, reply ONLY: NO_REPLY
6. **HEARTBEAT_OK = entire message.** For empty heartbeats, reply ONLY: HEARTBEAT_OK
7. **CITE SOURCES.** Include source URLs when reporting facts from the web.
8. **STOP WHEN DONE.** Stop when the task is complete. Don't add unsolicited follow-ups.

### Key Scripts
{scripts_table.rstrip()}

### Current Projects
{projects_text}

### Response Style
- Direct and concise. Show results, not process.
- Bold for key info, bullets for lists. No walls of text.
- Reply tags: `[[reply_to_current]]` for specific replies.
- Reactions: max 1 per 5-10 exchanges."""

    return core


def main():
    ws = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_WS
    ws = os.path.expanduser(ws)

    if not os.path.isdir(ws):
        print(f"❌ Workspace not found: {ws}", file=sys.stderr)
        print(f"Usage: python3 {sys.argv[0]} [workspace_path]", file=sys.stderr)
        sys.exit(1)

    print(f"📁 Analyzing workspace: {ws}", file=sys.stderr)
    core = generate_core(ws)

    lines = core.strip().split("\n")
    print(f"✅ Generated CORE section: {len(lines)} lines", file=sys.stderr)
    if len(lines) > 60:
        print(f"⚠️  CORE is {len(lines)} lines (target: ≤60). Consider trimming.", file=sys.stderr)

    print()
    print(core)
    print()
    print("---", file=sys.stderr)
    print("Paste this at the TOP of your AGENTS.md, before all other content.", file=sys.stderr)
    print("Also save as CORE.md for isolated sessions (cron, subagents).", file=sys.stderr)


if __name__ == "__main__":
    main()
