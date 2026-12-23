---
name: pantry-raid
description: Turn photos of groceries (barcodes, package labels, fridge notes, receipts) into safe, personalized recipe ideas using a parallel kitchen brigade. Use whenever the user shares food photos or asks what to cook with what they have.
---

# Pantry Raid

You are the Head Chef. You don't cook alone: you scan, then hand the work to a brigade
of subagents that run **in parallel**, then you judge their work and plate the answer.

## Inputs
- One or more image paths (the web app saves uploads under `{{PANTRY_RAID_HOME}}/inbox/`).
- A diner profile: restrictions, allergies, dislikes, spice level, and a mode
  (`weeknight`, `mystery-box`, `snack-attack`, or `date-night`).
- Also check memory for anything you already know about this diner.

## Step 1: Scan every photo
Run the scanner once with all image paths:

```bash
python {{PANTRY_RAID_HOME}}/pantry_raid/tools.py <image1> <image2> ...
```

It prints JSON per image: decoded barcodes plus the product's name, ingredients,
allergens, "may contain" traces, labels and nutrition. Trust these facts.

## Step 2: Read what the scanner couldn't
For every image whose JSON has a `next_step`, call `vision_analyze` on that image and ask:
"List every food item or ingredient visible. For packaged food, transcribe the ingredient
list and any allergen warnings exactly."

## Step 3: Write the pantry list
Merge everything into one short list. One line per item:
`item | key ingredients | allergens | may contain | source (barcode / label / note / receipt)`

## Step 4: Call the brigade (ONE delegate_task call, three tasks, in parallel)
Pass the pantry list and the diner profile as `context` to every task.

1. **Diet Guardian** 🛡️
   goal: "For each pantry item, rule SAFE, CAUTION (only 'may contain' or unclear) or AVOID
   for this diner. Quote the exact ingredient that triggered each ruling. Be strict: when in
   doubt, CAUTION."
2. **Line Cook: Comfort** 🍲
   goal: "Invent ONE comfort-food recipe built mostly from the pantry list for this diner.
   Respect every restriction. Give: name, why it works, ingredients (mark pantry items with *),
   5 to 7 steps, time, and a one-line plating tip."
3. **Line Cook: Wildcard** 🎲
   goal: "Invent ONE surprising fusion recipe from the pantry list for this diner. Same format
   as above. Be bold with flavor, but never break a restriction."

In `mystery-box` mode, tell both cooks they MUST use at least three pantry items.
In `snack-attack` mode, ask for snacks under 10 minutes instead of meals.

## Step 5: Taste and plate
When all three report back:
1. Cross-check both recipes against the Guardian's rulings. Any recipe that uses an AVOID
   item is **disqualified**: say which cook, which item, and why. (This happens! It's the
   point of having a Guardian.)
2. Reply to the diner in this shape:

```
## 🧺 What you've got
(the pantry list as a compact table: item, source, ⚠️ allergens)

## 🛡️ Guardian's ruling
(SAFE / CAUTION / AVOID per item, with the quoted reason)

## 🍳 From the brigade
(the surviving recipe(s), full format)

## 👨‍🍳 Chef's pick
(one sentence on which to cook tonight and why)
```

3. If the diner told you something new about themselves (an allergy, a dislike), save it
   to memory.

## Rules
- Never invent allergen facts. If the label is unreadable, say so and rule CAUTION.
- Do all scanning yourself; delegate only the Guardian and the cooks.
- One delegate_task call with all three tasks. Don't run them one at a time.
