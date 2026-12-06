---
name: asha-prompt-patcher
description: Generate rebalanced Claude Code system prompt files. Fetches current prompts from Piebald-AI, applies roman01la's thoroughness-vs-brevity rebalancing, outputs modified prompt markdown files ready for tweakcc. Use when asked to patch or rebalance Claude Code prompts.
---

# Prompt Patcher

Generate rebalanced system prompt files that fix Claude Code's corner-cutting behavior. Outputs actual prompt markdown — not a patch script.

## Context

Claude Code's system prompt has a ~5:1 ratio of "be minimal/concise/simple" vs "be thorough" instructions. This skill fetches the current prompts, applies rebalancing, and produces modified prompt files.

## Step 1: Gather current prompts

1. Get the installed Claude Code version:
   ```bash
   claude --version 2>&1
   ```

2. Fetch the Piebald-AI README to get the full prompt listing and identify which files contain brevity/thoroughness instructions:
   ```
   https://raw.githubusercontent.com/Piebald-AI/claude-code-system-prompts/main/README.md
   ```

3. Fetch the key prompt files that need rebalancing. Use raw GitHub URLs:
   ```
   https://raw.githubusercontent.com/Piebald-AI/claude-code-system-prompts/main/system-prompts/{filename}.md
   ```

   Priority targets (these contain the brevity instructions that affect work quality):
   - The "output efficiency" / "doing tasks" / "tone and style" sections
   - Subagent delegation prompts
   - Explore agent prompt
   - Plan agent prompt
   - Any prompt containing "gold-plate", "simplest approach", "extra concise", "don't add", "three similar lines"

4. Fetch roman01la's patch script as a reference for the rebalancing philosophy:
   ```
   https://gist.githubusercontent.com/roman01la/483d1db15043018096ac3babf5688881/raw/patch-claude-code.sh
   ```

## Step 2: Analyze and classify

For each fetched prompt, identify instructions that:

1. **KEEP as-is**: Genuinely about communication style (short messages, no filler)
2. **REWRITE**: Conflates communication brevity with implementation quality
3. **REMOVE/REPLACE**: Actively discourages thoroughness in code work

## Step 3: Generate modified prompt files

Save modified prompts to `claude-prompts/` in the working directory or to a directory the user specifies. Keep the same filenames as Piebald uses.

Each file should contain the full prompt text with rebalancing applied. Only modify files that need changes — don't touch prompts that are fine as-is.

### Rebalancing principles

Apply these transformations:

| Principle | Original direction | Rebalanced direction |
|-----------|-------------------|---------------------|
| Approach selection | "Try the simplest approach" | "Choose the approach that correctly and completely solves the problem" |
| Communication vs work | Conflated into one brevity instruction | Explicitly separated — brevity applies to messages, NOT to code thoroughness |
| Scope | "Match scope exactly to request" | "Address closely related issues when fixing them is clearly the right thing to do" |
| Error handling | "Don't add error handling for impossible scenarios" | "Add error handling at real boundaries where failures can occur" |
| Abstraction | "Three similar lines is better than premature abstraction" | "Use judgment — extract when duplication causes real maintenance risk" |
| Subagent quality | "Don't gold-plate" | "Do the work a careful senior developer would do, including edge cases" |
| Explore agent | "Fast agent...as quickly as possible" | "Be thorough. Do not sacrifice completeness for speed" |
| Tone | "short and concise" | "clear and appropriately detailed for the complexity" |

### Key rule

When rewriting, preserve the original intent where it's about *communication* style. The goal is NOT to make Claude verbose — it's to stop Claude from using "be concise" as an excuse to write incomplete code.

## Step 4: Output

1. Save each modified prompt file in the output directory as `{original-filename}.md`
2. Create an `index.md` in the same directory listing all modified files with a one-line diff summary
3. Show a summary table: `# | File | What changed | Why`

## Step 5: Application options

Tell the user how to apply:

1. **tweakcc** (recommended): Install Piebald-AI/tweakcc, copy modified files to its prompts directory, run `tweakcc patch`
2. **Manual reference**: Read the modified prompts to understand what Claude Code is being told, then counter-instruct via CLAUDE.md rules where possible
3. **CLAUDE.md overlay**: For instructions that can be overridden from CLAUDE.md, generate equivalent rules (note: this is weaker than prompt patching but requires no binary modification)

For option 3, generate a `prompt-rebalance-rules.md` file that could be appended to CLAUDE.md as a partial workaround.
