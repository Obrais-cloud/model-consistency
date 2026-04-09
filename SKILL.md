---
name: model-consistency
description: >
  Maintain consistent agent behavior across different LLM models (Opus, Sonnet, Haiku, Gemini,
  DeepSeek, Grok, etc.). Use when setting up a new agent, switching models, or when responses
  feel erratic after a model change. Generates a compact CORE behavior profile, restructures
  AGENTS.md for multi-model compatibility, and provides a structural lint checker.
---

# Model Consistency — Cross-Model Behavior Stability

## The Problem

Models vary in instruction-following depth. Placing critical rules early in the file
improves compliance across models. Common failure modes when switching models include:

- Identity drift (forgets persona)
- Tool avoidance (announces instead of calling tools)
- Rule skipping (ignores verification, retries, security rules)
- Style inconsistency (different tone/format per model)

These issues stem from positional bias (primacy/recency effects), attention degradation
under long context, and model-specific instruction-following quirks — not a hard line cutoff.

## The Solution: CORE Profile Architecture

Structure your `AGENTS.md` in two tiers:

### Tier 1: CORE (top of file) — High-priority rules for ALL models
A compact profile containing ONLY the essentials. Placing it first maximizes compliance.

### Tier 2: Full Rules (below CORE) — Extended guidance
Extended rules, workflows, and detailed guidance. Strong models read it all; weaker models
benefit from having the essentials already covered in CORE.

## How to Use

### Step 1: Generate your CORE profile

Run the generator script:
```bash
python3 scripts/generate_core.py
```

This analyzes your existing `AGENTS.md`, `SOUL.md`, `USER.md`, `IDENTITY.md`, `MEMORY.md`, `HEARTBEAT.md`, and workspace `scripts/` to produce a compact CORE section. Review and edit the output before applying.

Or create manually — see `references/CORE_TEMPLATE.md` for the template.

### Step 2: Restructure AGENTS.md

Insert the CORE section at the TOP of your `AGENTS.md`, before all other content:

```markdown
# AGENTS.md

> ⚡ **ALL MODELS: Read the CORE section below FIRST. It is mandatory.**

---

## ⚡ CORE — Compact Behavior Profile (MANDATORY)
[your generated CORE here]

---

## Full Rules (below here — read if context window allows)
[your existing AGENTS.md content]
```

### Step 3: Create CORE.md standalone mirror

Copy the CORE section into a standalone `CORE.md` file at workspace root.
This is for isolated sessions (cron jobs, subagents) that don't get `AGENTS.md` injected.

### Step 4: Test with your models

Run the lint check:
```bash
python3 scripts/core_lint.py
```

Or manually send the test prompts from `references/TEST_PROMPTS.md`.

## CORE Section Rules

1. **Keep it compact.** Shorter CORE = higher compliance. Aim for ≤60 lines / ≤800 tokens.
2. **Every critical rule goes here.** If a model skipping it would break your agent, it belongs in CORE.
3. **Use tables for reference data.** Models parse tables better than prose for lookup info.
4. **No explanations.** Rules only. "Do X" not "We do X because Y."
5. **Update CORE when projects change.** Stale project info causes hallucination.
6. **Include a script cheatsheet.** Models need to know which tools exist to use them.

## ⚠️ Important: Prompt Assembly Order

**Your AGENTS.md is often NOT at the top of what the model actually sees.**

Most agent frameworks (OpenClaw, LangChain, CrewAI, Aider, etc.) concatenate your
`AGENTS.md` into a system prompt along with a runtime preamble, tool specifications,
skill manifests, and conversation history. The CORE section you placed at "line 1" of
AGENTS.md may actually appear thousands of tokens into the final prompt.

**What to do:**
- Check your framework's prompt assembly order to see where AGENTS.md is injected
- In OpenClaw: AGENTS.md appears after the runtime preamble and skill list
- If your framework supports it, configure CORE to be injected as early as possible
- For models that weight user turns over system prompts (e.g., DeepSeek), consider
  re-injecting key rules in the first user turn or as periodic reminders
- The CORE approach improves compliance but does **not guarantee** it — see README
  Limitations section

## Maintenance

- Review CORE monthly or when switching projects
- After adding a new critical workflow, add its entry to the CORE scripts table
- Run compat test after every model switch
- If a model fails >2 tests, it needs a stronger CORE or isn't suitable for your workflow
