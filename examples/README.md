# Examples: real Nano Banana 3 outputs

Every file here came straight out of `gemini-nano-banana-3` on Dec 9, 2026 (1K size, aspect ratio 4:5, 895x1120
pixels), untouched, so each still carries Google's SynthID watermark and C2PA content credentials. Only the strips
in `previews/` were assembled afterwards, for the README.

You can run the checks on these files without an API key:

```sh
S=~/.claude/skills/nano-banana-3/scripts
cd ~/claude-nano-banana/examples
python3 $S/diff_check.py cafe/01_base.jpg cafe/02_mug_ff6b35.jpg
python3 $S/restack.py cafe/04_spanish.jpg cafe/layers/sign.png cafe/layers/plant.png cafe/layers/mug.png \
  cafe/layers/croissant.png --background cafe/layers/background.jpg --out /tmp/restack-demo
```

## The café chain (`cafe/`)

Each picture was made from the one before it. "Changed" = share of pixels that moved more than 30/255 against the
previous picture, measured with `diff_check.py`.

| File | Prompt | Changed |
|---|---|---|
| `01_base.jpg` | Generate a photorealistic photo of a small light-wood café table by a sunny window. On the table: a plain white ceramic coffee mug, a croissant on a small white plate, a little potted green plant, and a small black A-frame chalkboard sign with the hand-lettered words FRESH COFFEE in white chalk. Soft morning light, shallow depth of field, 50mm lens, portrait framing. The sign's words must be sharp and readable. No people, no logos. | new |
| `02_mug_ff6b35.jpg` | Change only the coffee mug's color to exactly #FF6B35 (a bright orange). Keep everything else in the image exactly the same: the same framing, crop, camera angle, light, table and every other object. Photorealistic. | 2.42 % |
| `03_font_cooper_black.jpg` | Change only the font of the words on the chalkboard sign to a bold, rounded retro serif font in the style of Cooper Black. Keep the same words, the same white color and the same position. Keep everything else in the image exactly the same: the same framing, crop, camera angle, light, table and every other object. Photorealistic. | 0.83 % |
| `04_spanish.jpg` | Translate only the words on the chalkboard sign into Spanish, keeping the same font, color, size and position on the sign. Keep everything else in the image exactly the same: the same framing, crop, camera angle, light, table and every other object. Photorealistic. | 0.85 % |
| `05_mug_removed.jpg` (from 04) | Remove only the coffee mug from this photo and fill in the table surface and background that were hidden behind it, so it looks like the mug was never there. Keep everything else in the image exactly the same: the same framing, crop, camera angle, light, table and every other object. Photorealistic. | 2.56 % |

Against the original picture, the three chained edits together changed 3.77 % of the pixels.

## The layers (`cafe/layers/`, all from `04_spanish.jpg`)

| File | Prompt |
|---|---|
| `background.jpg` | Remove the coffee mug, the croissant and its plate, the potted plant and the chalkboard sign from this photo, and fill in the table and the background behind them so it looks like they were never there. Keep the framing, the light and everything else exactly the same. |
| `mug.png` | Isolate only the coffee mug on a fully transparent background (PNG with an alpha channel). Keep the mug exactly as it looks in the photo, complete and uncropped, same size and position in the frame. |
| `sign.png`, `plant.png`, `croissant.png` | The same, for "the chalkboard sign, with its words", "the potted plant" and "the croissant and its plate". |

All four cutouts came back as real RGBA PNGs (82 to 98 % of their pixels fully transparent). Lined up by
`restack.py`: the sign, the plant and the mug were exactly in place (0 px off); the croissant came back 2.4 times too
big and re-centred and had to be moved 228 px right and 218 px down at 41 % of its returned size. Rebuilt on the
background, the picture differs from `04_spanish.jpg` in 6.6 % of its pixels (19.1 % with the layers as returned),
mostly the shadows that no layer carries.

## The puppy (`puppy/`)

| File | Prompt |
|---|---|
| `puppy_in_grass.jpg` | Generate a photorealistic photo of a fluffy golden retriever puppy sitting in tall green grass, backlit by warm late-afternoon sun with glowing rim light on its fur. The grass is tall and dense enough that it completely hides the puppy's paws and lower legs: no paw is visible anywhere. Portrait framing, shallow depth of field. |
| `puppy_cutout.png` | Cut the whole puppy out onto a fully transparent background (PNG with an alpha channel), as a complete puppy that includes its paws and lower legs, which are hidden by the grass in the photo. Keep its fur, face, pose, size and position exactly the same, with every hair of the backlit fur intact and no green fringe. |

The paws in the cutout were drawn by the model: the photo never showed them.
