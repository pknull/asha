---
name: rpg-dice
description: >-
  Roll dice, draw cards and compute exact odds with the rpg-dice and
  rpg-card libraries. Use for roll 3d6, draw a tarot card, what are the
  chances for this dice expression, or when another skill needs a real
  roll, draw or probability. Deciding whether and what to roll goes to
  rpg-rulings.
---

# Dice and cards

Rolls, draws and exact odds. It decides nothing about a game: whether to roll,
the target and what a result means belong to the caller.

## Requirements

[rpg-dice](https://github.com/pknull/rpg-dice) 0.5.0 or later and
[rpg-card](https://github.com/pknull/rpg-card) 0.3.0 or later:

```bash
pip install "git+https://github.com/pknull/rpg-dice.git@v0.5.0"
pip install "git+https://github.com/pknull/rpg-card.git@v0.3.0"
```

or local checkouts on `PYTHONPATH`. Without them a script says what is missing
and exits 2.

## Notation

Each term runs: dice, `+N` per die, `=+N` total, success, then methods such as
`kh`, `x`, `f`, then a total check `t`. Terms add (`1d8+1d6`); parentheses
group them (`(1d10>=6)+(1d8>=6)`), and a total check across several terms needs
a group (`(1d20+1d4)t>=10`). Game meaning stays outside the notation: what a
face counts as, outcome bands, which dice a push rerolls.

## Scripts

Run each with `--help` for its options.

- `scripts/roll.py EXPR [EXPR ...]`: roll for real, with `--label`, `--hidden`
  and an optional `--log`.
- `scripts/draw.py --deck DECK`: draw from standard or tarot decks, one-off or
  with a `--state` file kept between draws, with exact `--odds` for the next
  card and an optional `--log`. Exit 3 means the draw completed and any
  requested state was saved, but logging failed: use the printed result, do not
  repeat the draw, and inspect the log before repairing it.
- `scripts/dice_odds.py EXPR [EXPR ...]`: exact odds, with a seeded sample as a
  check; `--bands 7,10` gives 6 or less, 7-9 and 10 or more. Chains beyond the
  explosion depth limit are reported, and each chance can be higher by up to
  that much.

## Rules

- Play rolls and draws are unseeded; `--seed` is for tests and replays.
- Report the printed result as it is. Never reroll or invent one.
- Hidden results and a deck state file are GM-only.
- Say whether each figure is exact or sampled.
