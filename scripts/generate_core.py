#!/usr/bin/env python3
"""
CORE Profile Generator
======================
Analyzes existing workspace files (AGENTS.md, SOUL.md, USER.md, IDENTITY.md)
and generates a compact CORE section for multi-model compatibility.

Usage:
    python3 generate_core.py [workspace_path] [--verbose]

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
MAX_LANGUAGE_LEN = 120
MAX_PERSONALITY_LEN = 200

VERBOSE = False


def vlog(msg):
    """Print verbose info to stderr when --verbose is set."""
    if VERBOSE:
        print(f"[verbose] {msg}", file=sys.stderr)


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
    """Read file with size cap and encoding fallback."""
    try:
        size = os.path.getsize(path)
        if size > max_bytes:
            print(
                f"⚠️  {path} is {size // 1024}KB — reading first {max_bytes // 1024}KB only",
                file=sys.stderr,
            )
        # Try UTF-8 first, fall back to latin-1
        for enc in ("utf-8", "latin-1", "cp1252"):
            try:
                with open(path, encoding=enc, errors="strict") as f:
                    content = f.read(max_bytes)
                vlog(f"read {path} ({enc}, {len(content)} chars)")
                return content
            except (UnicodeDecodeError, LookupError):
                continue
        # Last resort: replace errors
        with open(path, encoding="utf-8", errors="replace") as f:
            content = f.read(max_bytes)
        vlog(f"read {path} (utf-8 with replacements, {len(content)} chars)")
        return content
    except (FileNotFoundError, OSError):
        vlog(f"file not found or unreadable: {path}")
        return ""


def _first_match(patterns, content, group=1, label=""):
    """
    Try a list of compiled regex patterns against content.
    Return (match_value, pattern_description) for the first match, or (None, None).
    """
    for pat, desc in patterns:
        m = re.search(pat, content)
        if m:
            val = m.group(group).strip()
            if val:
                vlog(f"  {label}: matched '{desc}' → '{val[:60]}'")
                return val, desc
    return None, None


def extract_yaml_frontmatter(content):
    """Extract key:value pairs from YAML frontmatter (--- block at top)."""
    m = re.match(r"^---\s*\n(.*?)\n---", content, re.DOTALL)
    if not m:
        return {}
    block = m.group(1)
    result = {}
    for line in block.split("\n"):
        kv = re.match(r"^(\w[\w\-_]*):\s*(.+)", line)
        if kv:
            result[kv.group(1).lower()] = kv.group(2).strip()
    vlog(f"  YAML frontmatter keys: {list(result.keys())}")
    return result


def extract_agent_name(soul_content, identity_content, agents_content):
    """
    Try multiple patterns to find the agent name.
    Priority: IDENTITY.md > SOUL.md > AGENTS.md YAML frontmatter > AGENTS.md text
    """
    patterns = [
        # IDENTITY.md: "You are **Name**." or "You are **Name**"
        (r"[Yy]ou are \*\*([A-Za-z][\w\s]{0,38}?)\*\*", "You are **X**"),
        # "**Name:** X" in any file
        (r"\*\*[Nn]ame:\*\*\s*([^\n]+)", "**Name:** X"),
        # "# X" as first H1
        (r"^#\s+([A-Za-z][\w\s]{0,38}?)\s*$", "# X (H1)"),
        # "name: X" plain text
        (r"(?m)^[Nn]ame:\s*([^\n]+)", "name: X"),
    ]

    for content, source in [
        (identity_content, "IDENTITY.md"),
        (soul_content, "SOUL.md"),
        (agents_content, "AGENTS.md"),
    ]:
        if not content:
            continue
        # Try YAML frontmatter first
        fm = extract_yaml_frontmatter(content)
        if "name" in fm:
            val, safe = sanitize(fm["name"], MAX_NAME_LEN)
            if safe and val:
                vlog(f"  agent_name: YAML frontmatter in {source} → '{val}'")
                return val

        for pat, desc in patterns:
            m = re.search(pat, content, re.MULTILINE)
            if m:
                val, safe = sanitize(m.group(1).strip(), MAX_NAME_LEN)
                if safe and val:
                    vlog(f"  agent_name: '{desc}' in {source} → '{val}'")
                    return val

    vlog("  agent_name: no match found, using placeholder")
    return "[AGENT_NAME]"


def extract_user_name(user_content):
    """Extract user's full name."""
    patterns = [
        (r"\*\*[Nn]ame:\*\*\s*([^\n]+)", "**Name:** X"),
        (r"\*\*[Ff]ull [Nn]ame:\*\*\s*([^\n]+)", "**Full Name:** X"),
        (r"(?m)^[Nn]ame:\s*([^\n]+)", "name: X"),
        (r"\*\*[Cc]ontact:\*\*\s*([^\n,@(]+)", "**Contact:** X"),
    ]
    val, desc = _first_match([(p, d) for p, d in patterns], user_content, label="user_name")
    if val:
        clean, safe = sanitize(val, MAX_NAME_LEN)
        return clean if safe and clean else "[USER_NAME]"
    return "[USER_NAME]"


def extract_handle_and_id(user_content, agents_content="", memory_content=""):
    """
    Extract social handle and user ID from workspace files.
    Searches USER.md, AGENTS.md, MEMORY.md in priority order.
    Tries Telegram, Discord, Slack, Email, generic handle patterns.
    Also searches for patterns like @username or (id: NNNNN).
    """
    handle = None
    user_id = None

    all_sources = [
        (user_content, "USER.md"),
        (agents_content, "AGENTS.md"),
        (memory_content, "MEMORY.md"),
    ]

    for content, source in all_sources:
        if not content:
            continue

        # Telegram: **Telegram:** @handle (id: 123) or **Telegram:** @handle
        tg = re.search(
            r"\*\*Telegram:\*\*\s*(@[\w.]+)(?:[^\n]*?\bid:\s*(\d+))?",
            content,
        )
        if tg and handle is None:
            h, safe = sanitize(tg.group(1), MAX_NAME_LEN)
            if safe and h:
                handle = h
                if tg.group(2):
                    uid, safe2 = sanitize(tg.group(2), 20)
                    if safe2 and uid:
                        user_id = uid
                vlog(f"  handle: Telegram in {source} → '{handle}', id → '{user_id}'")
                if handle and user_id:
                    return handle, user_id
                # Keep looking for ID if we only got handle

        # Also try **Telegram:** @handle (id: 123) with id on same line
        if handle is None:
            tg2 = re.search(
                r"\*\*Telegram:\*\*\s*([^\n]*?(\d{6,}))",
                content,
            )
            if tg2:
                line = tg2.group(1)
                # Extract @handle
                hm = re.search(r"(@[\w.]+)", line)
                if hm:
                    h, safe = sanitize(hm.group(1), MAX_NAME_LEN)
                    if safe and h:
                        handle = h
                # Extract numeric id
                idm = re.search(r"(\d{6,})", line)
                if idm:
                    uid, safe2 = sanitize(idm.group(1), 20)
                    if safe2 and uid:
                        user_id = uid
                if handle:
                    vlog(f"  handle: Telegram (broad) in {source} → '{handle}', id → '{user_id}'")
                    if handle and user_id:
                        return handle, user_id

        # Discord: **Discord:** @handle#1234 or handle
        if handle is None:
            dc = re.search(r"\*\*Discord:\*\*\s*(@?[\w.#]+)", content)
            if dc:
                h, safe = sanitize(dc.group(1), MAX_NAME_LEN)
                if safe and h:
                    handle = h
                    vlog(f"  handle: Discord in {source} → '{handle}'")

        # Slack: **Slack:** @handle
        if handle is None:
            sl = re.search(r"\*\*Slack:\*\*\s*(@[\w.]+)", content)
            if sl:
                h, safe = sanitize(sl.group(1), MAX_NAME_LEN)
                if safe and h:
                    handle = h
                    vlog(f"  handle: Slack in {source} → '{handle}'")

        # Generic: **Username:** X or **Handle:** X
        if handle is None:
            gn = re.search(r"\*\*(?:Username|Handle|User):\*\*\s*([@\w.]+)", content)
            if gn:
                h, safe = sanitize(gn.group(1), MAX_NAME_LEN)
                if safe and h:
                    handle = h
                    vlog(f"  handle: generic field in {source} → '{handle}'")

        # Scan for @username patterns near "user" or "human" context
        if handle is None:
            at_match = re.search(
                r"(?:[Uu]ser|[Hh]uman|[Oo]wner|[Bb]rais|[Uu]suario).*?(@[\w.]{2,})",
                content,
            )
            if at_match:
                h, safe = sanitize(at_match.group(1), MAX_NAME_LEN)
                if safe and h:
                    handle = h
                    vlog(f"  handle: @username scan in {source} → '{handle}'")

        # Scan for (id: NNNNN) or just a large numeric ID near username
        if user_id is None:
            id_match = re.search(r"\(id:\s*(\d{6,})\)", content)
            if id_match:
                uid, safe2 = sanitize(id_match.group(1), 20)
                if safe2 and uid:
                    user_id = uid
                    vlog(f"  user_id: (id: NNNNN) in {source} → '{user_id}'")

        # Plain numeric id pattern: "id 1382220688" or "id: 1382220688"
        if user_id is None:
            id_plain = re.search(r"\bid[:\s]+(\d{6,})\b", content)
            if id_plain:
                uid, safe2 = sanitize(id_plain.group(1), 20)
                if safe2 and uid:
                    user_id = uid
                    vlog(f"  user_id: plain id in {source} → '{user_id}'")

    # Email fallback for handle (search all sources)
    if handle is None:
        for content, source in all_sources:
            if not content:
                continue
            em = re.search(r"\*\*Email:\*\*\s*([\w.+\-]+@[\w.\-]+)", content)
            if em:
                email = em.group(1)
                username = email.split("@")[0]
                h, safe = sanitize(username, MAX_NAME_LEN)
                if safe and h:
                    handle = h
                    vlog(f"  handle: Email in {source} → '{handle}'")
                    break

    return (handle or "[HANDLE]"), (user_id or "[ID]")


def extract_language(user_content, soul_content, agents_content, memory_content=""):
    """
    Extract language preference. Tries multiple field name variants
    across multiple files. Also detects language mentions in context.
    """
    # Field name patterns (case-insensitive) in order of preference
    field_pats = [
        r"\*\*Language:\*\*\s*([^\n]+)",       # English
        r"\*\*Idioma:\*\*\s*([^\n]+)",          # Spanish
        r"\*\*Langue:\*\*\s*([^\n]+)",          # French
        r"\*\*Sprache:\*\*\s*([^\n]+)",         # German
        r"\*\*Lang:\*\*\s*([^\n]+)",            # Short form
        r"\*\*Língua:\*\*\s*([^\n]+)",          # Portuguese
        r"\*\*Lingua:\*\*\s*([^\n]+)",          # Italian
        r"(?m)^[Ll]anguage:\s*([^\n]+)",        # Plain text
        r"(?m)^[Ii]dioma:\s*([^\n]+)",          # Plain text ES
        r"[Ll]anguage[:\s]+([A-Za-z/,\s]{3,40}?)(?:\.|,|\n|$)",  # Inline mention
    ]

    for content, source in [
        (user_content, "USER.md"),
        (agents_content, "AGENTS.md"),
        (soul_content, "SOUL.md"),
        (memory_content, "MEMORY.md"),
    ]:
        if not content:
            continue
        # Try YAML frontmatter
        fm = extract_yaml_frontmatter(content)
        for key in ("language", "idioma", "lang", "langue"):
            if key in fm:
                val, safe = sanitize(fm[key], MAX_LANGUAGE_LEN)
                if safe and val:
                    vlog(f"  language: YAML '{key}' in {source} → '{val}'")
                    return val

        for pat in field_pats:
            m = re.search(pat, content, re.IGNORECASE)
            if m:
                val, safe = sanitize(m.group(1).strip(), MAX_LANGUAGE_LEN)
                if safe and val:
                    vlog(f"  language: '{pat}' in {source} → '{val}'")
                    return val

    # Broader scan: look for language mentions in AGENTS.md context
    # e.g. "Spanish/Gallego with Brais" or "respond in X" or "Language: Spanish"
    lang_candidates = [
        r"(?:primary|main|default).*?(?:language|lang)[^:]*?:?\s*([A-Za-z]+(?:/[A-Za-z]+)?)",
        r"respond\s+in\s+([A-Za-z]+(?:\s+(?:and|or|/)\s+[A-Za-z]+)?)",
        r"\*\*Language:\*\*\s*([A-Za-z/,\s]+?)(?:\n|$)",
        r"[Ll]anguage[:\s]+([A-Za-z]+(?:/[A-Za-z]+)?)",
    ]

    # Also look for known language words in context like "Spanish (primary)"
    # by scanning AGENTS.md identity section
    for content, source in [(agents_content, "AGENTS.md"), (soul_content, "SOUL.md")]:
        if not content:
            continue
        for pat in lang_candidates:
            m = re.search(pat, content, re.IGNORECASE)
            if m:
                val = m.group(1).strip()
                # Sanity check: known language name
                known_langs = [
                    "Spanish", "English", "French", "German", "Portuguese",
                    "Italian", "Japanese", "Chinese", "Korean", "Arabic",
                    "Russian", "Dutch", "Polish", "Swedish", "Norwegian",
                    "Gallego", "Catalan", "Basque", "Hindi", "Turkish",
                ]
                for lang in known_langs:
                    if lang.lower() in val.lower():
                        clean, safe = sanitize(val, MAX_LANGUAGE_LEN)
                        if safe and clean:
                            vlog(f"  language: contextual scan in {source} → '{clean}'")
                            return clean
                        break

    vlog("  language: no match found")
    return "[LANGUAGE]"


def extract_timezone(user_content, soul_content, agents_content):
    """Extract timezone. Tries multiple field name variants."""
    field_pats = [
        r"\*\*Timezone:\*\*\s*([^\n]+)",
        r"\*\*Time zone:\*\*\s*([^\n]+)",
        r"\*\*TZ:\*\*\s*([^\n]+)",
        r"\*\*Zona horaria:\*\*\s*([^\n]+)",    # Spanish
        r"\*\*Fuseau horaire:\*\*\s*([^\n]+)",  # French
        r"\*\*Zeitzone:\*\*\s*([^\n]+)",        # German
        r"(?m)^[Tt]imezone:\s*([^\n]+)",
        r"(?m)^[Tt][Zz]:\s*([^\n]+)",
    ]

    for content, source in [
        (user_content, "USER.md"),
        (agents_content, "AGENTS.md"),
        (soul_content, "SOUL.md"),
    ]:
        if not content:
            continue
        fm = extract_yaml_frontmatter(content)
        for key in ("timezone", "tz", "time_zone"):
            if key in fm:
                val, safe = sanitize(fm[key], MAX_LANGUAGE_LEN)
                if safe and val:
                    vlog(f"  timezone: YAML '{key}' in {source} → '{val}'")
                    return val

        for pat in field_pats:
            m = re.search(pat, content, re.IGNORECASE)
            if m:
                val, safe = sanitize(m.group(1).strip(), MAX_LANGUAGE_LEN)
                if safe and val:
                    vlog(f"  timezone: '{pat}' in {source} → '{val}'")
                    return val

    vlog("  timezone: no match found")
    return "[TIMEZONE]"


def extract_personality(soul_content, agents_content):
    """
    Extract personality description.
    Reads ALL lines after a Personality/Character/Tone/Style header
    until the next header. Also checks YAML frontmatter.
    Multi-line results joined with '. ' (more natural than '|').
    Caps at MAX_PERSONALITY_LEN characters.
    """
    # Try YAML frontmatter
    for content, source in [(soul_content, "SOUL.md"), (agents_content, "AGENTS.md")]:
        fm = extract_yaml_frontmatter(content)
        for key in ("personality", "character", "tone", "style"):
            if key in fm:
                val, safe = sanitize(fm[key], MAX_PERSONALITY_LEN)
                if safe and val:
                    vlog(f"  personality: YAML '{key}' in {source} → '{val}'")
                    return val

    # Try markdown section headers
    header_pats = [
        r"##\s*(?:Personality|personality)\b",
        r"##\s*(?:Character|character)\b",
        r"##\s*(?:Tone|tone)\b",
        r"##\s*(?:Style|style)\b",
        r"##\s*(?:Personalidad|personalidad)\b",  # Spanish
        r"##\s*(?:Carácter|carácter)\b",
        r"##\s*(?:Persönlichkeit)\b",               # German
    ]

    for content, source in [(soul_content, "SOUL.md"), (agents_content, "AGENTS.md")]:
        if not content:
            continue
        for pat in header_pats:
            m = re.search(pat + r"\s*\n([\s\S]*?)(?=\n##|\n---|\Z)", content)
            if m:
                raw = m.group(1).strip()
                # Collect all non-empty, non-header lines
                lines = []
                for line in raw.split("\n"):
                    line = line.strip()
                    if line and not line.startswith("#"):
                        # Strip leading list markers
                        line = re.sub(r"^[-*+]\s*", "", line)
                        if line:
                            lines.append(line)
                # Join with '. ' for natural reading (not '|')
                combined = ". ".join(lines) if len(lines) > 1 else (lines[0] if lines else "")
                val, safe = sanitize(combined, MAX_PERSONALITY_LEN)
                if safe and val:
                    vlog(f"  personality: section '{pat}' in {source} → '{val}'")
                    return val

    vlog("  personality: no match found, using default")
    return "friendly, direct, proactive"


def extract_identity(soul_content, identity_content, user_content, agents_content="", memory_content=""):
    """Extract agent name, user info, language, timezone, personality."""
    identity = {}

    identity["agent_name"] = extract_agent_name(soul_content, identity_content, agents_content)
    identity["user_name"] = extract_user_name(user_content)
    identity["handle"], identity["user_id"] = extract_handle_and_id(
        user_content, agents_content, memory_content
    )
    identity["language"] = extract_language(user_content, soul_content, agents_content, memory_content)
    identity["timezone"] = extract_timezone(user_content, soul_content, agents_content)
    identity["personality"] = extract_personality(soul_content, agents_content)

    return identity


def scan_script_dirs(workspace):
    """
    Scan scripts/, bin/, tools/ directories for executable files.
    Returns list of relative paths like 'scripts/foo.py'.
    """
    SCRIPT_DIRS = ["scripts", "bin", "tools"]
    SCRIPT_EXTS = {".py", ".sh", ".js", ".ts", ".mjs", ".rb", ".go", ".bash"}
    found = []

    for d in SCRIPT_DIRS:
        dir_path = os.path.join(workspace, d)
        if not os.path.isdir(dir_path):
            continue
        try:
            for fname in sorted(os.listdir(dir_path)):
                ext = os.path.splitext(fname)[1].lower()
                if ext in SCRIPT_EXTS:
                    rel_path = f"{d}/{fname}"
                    found.append(rel_path)
                    vlog(f"  script scan: found {rel_path}")
        except OSError:
            vlog(f"  script scan: could not read {dir_path}")

    return found


def extract_scripts(agents_content, workspace=None):
    """
    Find script references in AGENTS.md AND scan actual directories.
    Merges both sources (dedup by basename, prefer path-qualified versions).
    - AGENTS.md references: detect task context from surrounding text
    - Directory scan: mark as [auto-detected]
    """
    EXT = r"(?:py|sh|js|ts|mjs|rb|go|bash)"
    DIR = r"(?:scripts|bin|tools|src)"

    patterns = [
        # Backtick-wrapped path with known dir prefix
        rf"`({DIR}/[\w.\-/]+\.{EXT})`",
        # Plain path with known dir prefix (not inside backticks)
        rf"(?<!`)({DIR}/[\w.\-/]+\.{EXT})(?!`)",
        # Backtick-wrapped bare filename (e.g. `something.py`)
        rf"`([\w.\-]+\.{EXT})`",
        # Plain bare filename (word boundary)
        rf"\b([\w.\-]+\.{EXT})\b",
    ]

    seen_basenames = {}  # basename → full path (prefer longer/path-prefixed)
    referenced = []

    for pat in patterns:
        for m in re.finditer(pat, agents_content):
            s = m.group(1)
            basename = os.path.basename(s)
            if basename not in seen_basenames:
                seen_basenames[basename] = s
            else:
                # Prefer the version with a directory prefix (longer path)
                if len(s) > len(seen_basenames[basename]):
                    seen_basenames[basename] = s

    # Collect in insertion order
    seen = set()
    for pat in patterns:
        for m in re.finditer(pat, agents_content):
            s = m.group(1)
            basename = os.path.basename(s)
            canonical = seen_basenames[basename]
            if canonical not in seen:
                seen.add(canonical)
                referenced.append(canonical)

    # Scan actual directories
    dir_scripts = []
    if workspace:
        dir_scripts = scan_script_dirs(workspace)

    # Merge: prefer referenced (they have context), add dir-scanned ones not already referenced
    referenced_basenames = {os.path.basename(s) for s in referenced}
    for script_path in dir_scripts:
        basename = os.path.basename(script_path)
        if basename not in referenced_basenames:
            # Add dir-scanned script — mark as auto-detected
            referenced.append(f"{script_path}|auto")
            referenced_basenames.add(basename)

    MAX_SCRIPTS = 12
    if len(referenced) > MAX_SCRIPTS:
        print(
            f"⚠️  Found {len(referenced)} script references, showing first {MAX_SCRIPTS}. Edit manually for the rest.",
            file=sys.stderr,
        )
        referenced = referenced[:MAX_SCRIPTS]

    vlog(f"  scripts found: {referenced}")
    return referenced


def extract_projects(user_content):
    """
    Extract current projects from USER.md curated section only.
    Only looks for ## Current Projects or ## Projects sections in USER.md.
    Falls back to placeholder if not found.
    Never extracts from MEMORY.md (too noisy).
    """
    # Only look in USER.md, and only in a curated section
    section_pats = [
        r"##\s*Current Projects?[^\n]*\n([\s\S]*?)(?=\n##|\n---|\Z)",
        r"##\s*Projects?[^\n]*\n([\s\S]*?)(?=\n##|\n---|\Z)",
        r"##\s*Active Projects?[^\n]*\n([\s\S]*?)(?=\n##|\n---|\Z)",
    ]

    for pat in section_pats:
        m = re.search(pat, user_content, re.IGNORECASE)
        if m:
            raw = m.group(1).strip()
            lines = []
            for line in raw.split("\n"):
                line = line.strip()
                if line and line.startswith(("-", "*", "+")):
                    # Keep bullet items
                    clean, safe = sanitize(line, 120)
                    if safe and clean:
                        lines.append(clean)
                elif line and not line.startswith("#"):
                    clean, safe = sanitize(line, 120)
                    if safe and clean:
                        lines.append(f"- {clean}")
            if lines:
                vlog(f"  projects: extracted {len(lines)} items from USER.md")
                return "\n".join(lines[:8])  # cap at 8 items

    vlog("  projects: no curated section found, using placeholder")
    return "- [Add your current projects here]"


def generate_core(workspace_path):
    """Generate the CORE section from workspace files."""
    agents = read_file(os.path.join(workspace_path, "AGENTS.md"))
    soul = read_file(os.path.join(workspace_path, "SOUL.md"))
    user = read_file(os.path.join(workspace_path, "USER.md"))
    identity_f = read_file(os.path.join(workspace_path, "IDENTITY.md"))
    memory = read_file(os.path.join(workspace_path, "MEMORY.md"))

    if not agents and not soul:
        print("⚠️  No AGENTS.md or SOUL.md found. Using template defaults.", file=sys.stderr)

    ident = extract_identity(soul, identity_f, user, agents, memory)

    # Check all fields for injection — refuse to emit if any are unsafe
    for field_name, field_val in ident.items():
        _, safe = sanitize(field_val, 500)
        if not safe:
            print(
                f"❌ Injection pattern detected in {field_name}: refusing to generate.",
                file=sys.stderr,
            )
            sys.exit(2)

    scripts = extract_scripts(agents, workspace=workspace_path)

    # Build scripts table
    scripts_table = "| Task | Script/Tool |\n|------|------------|\n"
    for s in scripts:
        auto_detected = s.endswith("|auto")
        s_clean = s.rstrip("|auto") if auto_detected else s
        # Strip the trailing "|auto" more carefully
        if "|auto" in s:
            s_clean = s[:s.rfind("|auto")]
        name = os.path.basename(s_clean)
        name = re.sub(r"\.\w+$", "", name).replace("_", " ").replace("-", " ").title()
        suffix = " [auto-detected]" if auto_detected else ""
        scripts_table += f"| {name}{suffix} | `{s_clean}` |\n"
    if not scripts:
        scripts_table += "| [Add your scripts here] | `scripts/example.py` |\n"

    # Projects: extract from USER.md curated section only (never MEMORY.md)
    projects_text = extract_projects(user)
    if projects_text == "- [Add your current projects here]":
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
    global VERBOSE

    args = sys.argv[1:]
    VERBOSE = "--verbose" in args
    ws_args = [a for a in args if not a.startswith("--")]
    ws = ws_args[0] if ws_args else DEFAULT_WS
    ws = os.path.expanduser(ws)

    if not os.path.isdir(ws):
        print(f"❌ Workspace not found: {ws}", file=sys.stderr)
        print(f"Usage: python3 {sys.argv[0]} [workspace_path] [--verbose]", file=sys.stderr)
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
