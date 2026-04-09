#!/usr/bin/env python3
"""
CORE Profile Generator
======================
Analyzes existing workspace files (AGENTS.md, SOUL.md, USER.md, IDENTITY.md)
and generates a compact CORE section for multi-model compatibility.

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

DEFAULT_WS = os.path.expanduser("~/.openclaw/workspace")

# Patterns that indicate prompt injection attempts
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


def sanitize(text, max_len=200):
    """
    Strip dangerous content from extracted fields.
    - Remove backticks, HTML tags, triple-quotes
    - Length-cap
    - Check for injection patterns
    Returns (clean_text, is_safe) tuple.
    """
    if not text:
        return ("", True)
    
    # Strip backticks
    text = text.replace("`", "")
    # Strip HTML tags
    text = re.sub(r"<[^>]+>", "", text)
    # Strip triple-quotes
    text = text.replace('"""', "").replace("'''", "")
    # Strip markdown control chars that could break structure
    text = re.sub(r"^#+\s*", "", text)  # leading headers
    # Collapse whitespace
    text = " ".join(text.split())
    # Length cap
    text = text[:max_len]
    
    # Check for injection patterns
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
            print(f"⚠️  {path} is {size // 1024}KB — reading first {max_bytes // 1024}KB only", file=sys.stderr)
        with open(path, encoding="utf-8") as f:
            return f.read(max_bytes)
    except (FileNotFoundError, OSError):
        return ""


def extract_identity(soul_content, identity_content, user_content):
    """Extract agent name, user info, language, timezone, personality."""
    identity = {}
    
    # Agent name — look for "You are **Name**" pattern first (more reliable)
    for content in [identity_content, soul_content]:
        # Try "You are **Name**" first
        m = re.search(r"[Yy]ou are \*\*(\w+)\*\*", content)
        if m:
            name, safe = sanitize(m.group(1), MAX_NAME_LEN)
            if safe and name:
                identity["agent_name"] = name
                break
        # Fall back to first bold word after Name:
        m = re.search(r"\*\*Name:\*\*\s*(.+)", content)
        if m:
            name, safe = sanitize(m.group(1).strip(), MAX_NAME_LEN)
            if safe and name:
                identity["agent_name"] = name
                break
    if "agent_name" not in identity:
        identity["agent_name"] = "[AGENT_NAME]"
    
    # User info from USER.md
    name_m = re.search(r"\*\*Name:\*\*\s*(.+)", user_content)
    if name_m:
        val, safe = sanitize(name_m.group(1).strip(), MAX_NAME_LEN)
        identity["user_name"] = val if safe and val else "[USER_NAME]"
    else:
        identity["user_name"] = "[USER_NAME]"
    
    tz_m = re.search(r"\*\*Timezone:\*\*\s*(.+)", user_content)
    if tz_m:
        val, safe = sanitize(tz_m.group(1).strip(), MAX_LANGUAGE_LEN)
        identity["timezone"] = val if safe and val else "[TIMEZONE]"
    else:
        identity["timezone"] = "[TIMEZONE]"
    
    lang_m = re.search(r"\*\*Language:\*\*\s*(.+)", user_content)
    if lang_m:
        val, safe = sanitize(lang_m.group(1).strip(), MAX_LANGUAGE_LEN)
        identity["language"] = val if safe and val else "[LANGUAGE]"
    else:
        identity["language"] = "[LANGUAGE]"
    
    tg_m = re.search(r"\*\*Telegram:\*\*\s*(\S+).*?(\d+)", user_content)
    if tg_m:
        handle, safe1 = sanitize(tg_m.group(1), MAX_NAME_LEN)
        uid, safe2 = sanitize(tg_m.group(2), 20)
        identity["handle"] = handle if safe1 and handle else "[HANDLE]"
        identity["user_id"] = uid if safe2 and uid else "[ID]"
    else:
        identity["handle"] = "[HANDLE]"
        identity["user_id"] = "[ID]"
    
    # Personality from SOUL.md — capture until next header for multi-line
    pers_m = re.search(r"(?:##\s*)?(?:Personality|personality)\s*\n([\s\S]*?)(?=\n##|\n---|\Z)", soul_content)
    if pers_m:
        raw = pers_m.group(1).strip()
        # Join multi-line into single line
        raw = " ".join(line.strip() for line in raw.split("\n") if line.strip())
        val, safe = sanitize(raw, MAX_PERSONALITY_LEN)
        identity["personality"] = val if safe and val else "friendly, direct, proactive"
    else:
        identity["personality"] = "friendly, direct, proactive"
    
    return identity


def extract_scripts(agents_content):
    """Find script references in AGENTS.md."""
    scripts = []
    # Match patterns like `scripts/something.ext` for common extensions
    for m in re.finditer(r"`((?:scripts|bin|tools)/[\w.\-]+\.(?:py|sh|js|ts|mjs|rb|go|bash))`", agents_content):
        scripts.append(m.group(1))
    # Deduplicate preserving order
    seen = set()
    unique = []
    for s in scripts:
        if s not in seen:
            seen.add(s)
            unique.append(s)
    if len(unique) > 8:
        print(f"⚠️  Found {len(unique)} scripts, showing first 8. Edit manually for the rest.", file=sys.stderr)
    return unique[:8]


def generate_core(workspace_path):
    """Generate the CORE section from workspace files."""
    agents = read_file(os.path.join(workspace_path, "AGENTS.md"))
    soul = read_file(os.path.join(workspace_path, "SOUL.md"))
    user = read_file(os.path.join(workspace_path, "USER.md"))
    identity_f = read_file(os.path.join(workspace_path, "IDENTITY.md"))
    
    if not agents and not soul:
        print("⚠️  No AGENTS.md or SOUL.md found. Using template defaults.", file=sys.stderr)
    
    ident = extract_identity(soul, identity_f, user)
    
    # Check all fields for injection — refuse to emit if any are unsafe
    for field_name, field_val in ident.items():
        _, safe = sanitize(field_val, 500)
        if not safe:
            print(f"❌ Injection pattern detected in {field_name}: refusing to generate.", file=sys.stderr)
            sys.exit(2)
    
    scripts = extract_scripts(agents)
    
    # Build scripts table
    scripts_table = "| Task | Script/Tool |\n|------|------------|\n"
    for s in scripts:
        name = os.path.basename(s)
        name = re.sub(r"\.\w+$", "", name).replace("_", " ").replace("-", " ").title()
        scripts_table += f"| {name} | `{s}` |\n"
    if not scripts:
        scripts_table += "| [Add your scripts here] | `scripts/example.py` |\n"
    
    # Projects: always placeholder — auto-extraction is too noisy (C5)
    projects_text = "- [Add your current projects here]"
    print("📝 Edit the 'Current Projects' section manually after generating.", file=sys.stderr)
    
    core = f"""## ⚡ CORE — Compact Behavior Profile (MANDATORY)

**This section is the highest priority.** Follow every rule here regardless of model.
If you read NOTHING else in this file, read THIS section completely.

### Identity
- **Name:** {ident['agent_name']}
- **User:** {ident['user_name']} ({ident['handle']}, id {ident['user_id']})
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
