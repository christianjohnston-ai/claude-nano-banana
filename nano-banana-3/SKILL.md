---
name: nano-banana-3
description: Use when editing or making images with Google's Nano Banana 3. Change one object, recolour to a hex, swap a font, translate text, cut out, split into layers, remove and fill, upscale.
license: MIT
metadata:
  version: "1.0.0"
  model: gemini-nano-banana-3
  verified: "2026-12-10"
---

# Nano Banana 3

Nano Banana 3 (`gemini-nano-banana-3`, released by Google on 2026-12-08) edits pictures by understanding what is
in them: it can change one object and leave the rest alone, recolour to an exact hex, restyle or translate the text
in a picture, cut objects out with real transparency, and draw what was hidden behind them. This skill makes those
edits come out right and **proves** it: after every edit, a pixel check reports what percent of the picture changed
and where. "Only the mug changed" is a claim; the heat map is the proof.

Everything here was learned from live calls (2026-12-09) and Google's own documentation (read 2026-12-10). Facts,
fields and sources: [references/api-notes.md](references/api-notes.md).

## When to use

- The person wants to change something in a picture: a colour, a font, the words on a sign, an object.
- They want an object cut out (a sticker, a product shot, a layer), something removed, or a picture split into layers.
- They want a new picture made, upscaled, or a layered SVG.
- They ask "can Nano Banana do X" or "why did my edit change other things".

## Before the first call

1. **The key.** Run `python3 <this skill>/scripts/nb3.py check` (free). If it says no key, tell the person to make
   one at https://aistudio.google.com/apikey (billing must be on: there is no free tier) and to run
   `python3 <this skill>/scripts/nb3.py key` **in their own Terminal window**. Never ask them to paste the key into
   the chat, never print it, never write it into a file in their project.
2. **Pillow and numpy** for the checks: `python3 -c "import PIL, numpy"`; if that fails,
   `python3 -m pip install --user pillow numpy` (or `brew install pillow numpy`). The calls work without them; the
   proof does not.
3. **Say the cost before a multi-call job.** About $0.04 per picture at the default 1K size (Google's price list
   plus the model's thinking); 2K $0.05, 4K $0.11, 8K $0.34 per image. `layers` makes one call per object plus one.

`<this skill>` is the folder this file is in. Output goes to `./nano-banana-out/` in the current folder unless
`--out` says otherwise; every call is written to `ledger.jsonl` there, before and after it runs.

## Choose the operation

| The person wants | Run | Notes |
|---|---|---|
| a new picture | `nb3.py generate "PROMPT" --aspect 4:5` | `--ref pic.png` (repeatable, up to 14) for a product, logo or character to keep consistent |
| one thing changed (colour, font, words, material) | `nb3.py edit IMAGE "Change only ..."` | adds the keep clause, then runs the change check |
| several changes | one `edit` per change, chained with `edit last "..."` | small steps stay local; one big prompt spreads |
| text translated | `nb3.py edit IMAGE "Translate only the words on the <thing> into <language>, keeping the same font, color, size and position"` | read the new words yourself |
| something gone, with what was behind it drawn in | `nb3.py remove IMAGE "the coffee mug"` | name the surface that should continue if you can |
| one object on a transparent background, in place | `nb3.py cutout IMAGE "the coffee mug"` | prints whether it has real alpha and whether it stayed in place |
| ...including parts the photo hides | `nb3.py cutout IMAGE "the whole puppy" --complete "its paws and lower legs, which are hidden by the grass"` | the hidden part is invented; say so |
| a centred sticker or product cutout | `nb3.py cutout IMAGE "the sneaker" --standalone` | Google's wording, not yet tested by us |
| the picture split into layers | `nb3.py layers IMAGE "the sign" "the plant" "the mug"` (2 to 5 objects) | proven path: clean background + one cutout each, then lines every layer up and re-stacks it |
| an edit fenced to an exact area | `nb3.py edit IMAGE "..." --mask mask.png` | Google's hard mask: PNG, same size, white = may change. Not yet tested by us |
| a bigger version | `nb3.py upscale IMAGE --size 4K` | pictures only, no prompt; 8K needs a 2K input. Not yet tested by us |
| a layered SVG with editable text | `nb3.py svg "PROMPT"` | returns `.svg` + `.png` preview. The model's SVG (real editable text) tested through Higgsfield; this request not yet sent by us |
| to know what was spent | `nb3.py ledger` | every call, file and cost |

`IMAGE` can be a path, `last` (the newest picture made in the output folder), or a name given earlier with `--name`.
Add `--dry-run` to any command to see the exact request without sending it (free).

"Not yet tested by us" means Google documents it for this model (references/api-notes.md) but we have not sent that
request ourselves. Use it, then look at the result before you trust it, and tell the person it is the first try.
"Tested through Higgsfield" means the model did it in Higgsfield, an app that runs the same model with the same
settings; the request nb3.py sends to Google for it has not been sent yet.

## Write the prompt like this

1. **Name only what changes**, and how exactly: "Change only the coffee mug's color to exactly #FF6B35 (a bright
   orange)." A hex plus a plain colour name; a font name plus a description; the exact words in quotes.
2. **End with the keep clause**: "Keep everything else in the image exactly the same: the same framing, crop, camera
   angle, light and every other object." (`edit` and `remove` add it; `--illustration` drops "Photorealistic.")
3. **One change per call.** Chain from the last output.
4. **Name things the way they look in the picture** ("the small black A-frame chalkboard sign"), so the model finds
   the right one. For a crowded picture, point with a drawing (draw a red box on a copy, send both: see
   prompt-patterns.md) or a mask.

Exact proven prompts and the café recipe from the video: [references/prompt-patterns.md](references/prompt-patterns.md).

## Prove every edit (do not skip)

After `edit` and `remove`, nb3.py runs `scripts/diff_check.py` and prints:

```
changed: 2.42 % of pixels (moved more than 30/255)
where:   x 12-321, y 656-808 (bottom-left)
verdict: LOCAL (2.42 % of pixels changed (local means at most 5.0 %))
heat map: nano-banana-out/02_edit_..._diff.png
```

- Read the numbers **and look at the heat map** (red = changed). The red should sit on the thing you named.
- For a hard check, give the area the edit may touch: `diff_check.py before.jpg after.jpg --box 15%,55%,40%,75%`
  passes only if under 1 % of the pixels outside the box changed.
- Report the numbers to the person with the picture ("only the mug changed: 2.4 % of pixels, all in the bottom
  left"). If the verdict is WIDE or the red is in the wrong place, say so and redo with a tighter prompt; do not
  present it as a clean edit.
- Our measured chain for reference (each against the picture before it): mug recolour 2.42 %, font change 0.83 %,
  translation 0.85 %, mug removed and filled 2.56 %.

For cutouts, nb3.py checks the alpha channel and the position. For layers, `scripts/restack.py` lines every layer up
with the original, re-stacks them, and reports how far each layer had drifted and how much of the rebuilt picture
differs from the original (`restacked.png`, `restacked_diff.png`, `layers.json`).

## Rules

- **No automatic retries.** A failed or timed-out call may still have been billed. Read `nb3.py ledger` first, change
  the prompt or the setting, then try again. Tell the person before a second paid attempt at the same thing.
- **Look at every result yourself** (open the picture) before you call it done. Faces, small text and hands need a
  close look.
- **People:** only edit photos of people who agreed to it. Never make a picture that could pass as a real record
  (a receipt, a document, a news photo) of something that did not happen.
- Everything this model makes carries an invisible SynthID watermark and C2PA credentials. Do not try to remove them.

## Traps (the full list is in references/gotchas.md)

- Cutouts can come back moved or resized even when told to keep their place. The croissant did it 3 times out of 3,
  even with Google's own wording and the transparent setting. Check, then line up.
- Layers lose their cast shadows, so re-stacked objects can look like they float.
- Every edit redraws the whole picture: tiny shifts everywhere are normal; untouched pixels are never byte-exact.
- Hidden parts (paws, the wall behind a mug) are invented, not recovered.
- Opaque results come back as JPEG, transparent ones as PNG.
- HTTP 403 "spend cap breached" = the key's Google project hit its spend cap: raise it in AI Studio.
- Older Gemini image docs list fields this model rejects (`numberOfImages`, `maxOutputTokens`): use api-notes.md only.

## Files

- `scripts/nb3.py`: every operation above; Python standard library only for the calls.
- `scripts/diff_check.py`: percent changed, where, verdict, heat map (needs Pillow + numpy).
- `scripts/restack.py`: line layers up with the original, re-stack, measure (needs Pillow + numpy).
- `references/api-notes.md`: the API, with the source and date of every fact, live vs documented.
- `references/prompt-patterns.md`: the exact prompts that worked, Google's patterns, the café demo recipe.
- `references/gotchas.md`: what goes wrong and what to do.
