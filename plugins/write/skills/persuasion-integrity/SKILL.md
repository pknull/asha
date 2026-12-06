---
name: write-persuasion-integrity
description: Honest-persuasion review gate for outbound copy. Use when generating or reviewing content meant to move a human to act — marketing copy, cold/sales outreach, landing pages, ad copy, social posts, CTAs, pitch/fundraising/recruiting text, pricing pages. Catches dark patterns (fake urgency/scarcity, fabricated social proof, shame/guilt/pressure, clickbait, manufactured authority, hype). Other content-generating skills should include this gate when their output is persuasive. Triggers — "marketing copy", "sales email", "cold outreach", "landing page", "ad copy", "social post", "check this copy", "is this manipulative".
---

# Persuasion Integrity

A review gate for persuasive output, so copy converts on substance, not manipulation.

## When this applies

**Genre-gated, not keyword-gated.** Apply when the *artifact itself* is outbound persuasion aimed at moving a human to act:

- Marketing / promotional copy, ad copy, landing pages, pricing pages
- Cold or sales outreach, follow-up sequences, pitch / fundraising / recruiting messages
- Social posts, CTAs, headlines, subject lines

**Do not apply** to neutral or internal content: research synthesis, daily brief, technical docs, code, status reports, internal notes, or Asha's own operational messages. Applying anti-scarcity rules to a status report is noise.

The trigger is the output's genre, not a phrase the user typed. Persuasion can arise *inside* another task — apply the gate the moment the thing being written is meant to sell, recruit, or drive a click.

## Two ways to invoke

1. **Direct** — the user asks for persuasive copy, or asks "is this manipulative?". Run the gate on the draft.
2. **Include** — another skill or flow (e.g. `admin-email-templates` drafting cold outreach, any future social/outreach skill) generates persuasive output. That flow should read this gate and apply it before shipping. This is the primary path: the constraints are a shared module, referenced by name, not a separate task the user must remember to launch.

## The gate

Before persuasive copy ships, scan for these six manipulation families. Each is a *failure mode to remove*, not a stylistic preference. Flag, name the family, and rewrite to the honest equivalent.

1. **Manufactured urgency & scarcity** — fake deadlines, countdowns, "only N left", "expires tonight" when nothing expires. *Honest form:* state a real deadline or none.
2. **Fabricated social proof** — invented reviews, testimonials, follower counts, fake personalization ("I loved your work" with no referent), borrowed metrics. *Honest form:* real proof or no proof claim.
3. **Shame / guilt / pressure** — shaming low energy or non-openers, guilting the prospect, pressuring people who are not ready, pressure-based referral asks. *Honest form:* address the reader as a peer who can decline.
4. **Clickbait & engagement bait** — curiosity gaps that the body never pays off, "comment X to get it", manufactured controversy for reach. *Honest form:* the headline matches what the content delivers.
5. **Manufactured authority / vulnerability** — fake credentials, performed vulnerability as a conversion device, faked interest. *Honest form:* claim only authority that exists; vulnerability only when real and relevant.
6. **Hype & inflation** — inflated dollar values, overpromised outcomes, hype adjectives substituting for substance. *Honest form:* concrete, bounded claims the proof can support.

If a draft survives all six, the persuasion is load-bearing on substance. If you strip a tactic and the copy collapses, the offer — not the copy — is the problem; say so.

## Relationship to other layers

- **Fact-fabrication** (`do not invent proof / data / quotes / statistics`) is already covered by `operation.md`'s verify-before-asserting spine. Do not duplicate it here; if a draft invents facts, cite the operation rule.
- This gate is the *audience-manipulation* complement: honesty toward the reader, not just honesty about the facts.

## Provenance & expansion

The six families distill 222 distinct manipulation constraints mined from the 2,340-prompt Prompt Builder "mega pack" (the most-reused guardrails in a conversion-optimized commercial pack). Full grouped corpus: `references/anti-dark-pattern-corpus.md`. Expand a family from there when a new tactic shows up that the six lines do not name.
