# Prompt patterns for Nano Banana 3

The **proven** prompts below are the exact words that worked in live calls on 2026-12-09 (one image each,
`finishReason: STOP`, no retries). The numbers are what `diff_check.py` measured against the picture before the edit
(pixels that moved more than 30/255). Patterns marked **Google** are from Google's own guide for this model and have
not been sent by us yet.

## The rule behind every edit

1. **Name only what changes.** One object, one property: "Change only the coffee mug's colour to ...".
2. **Say how exactly.** A hex code, a font name, a language, a material. Vague words get vague results.
3. **End with the keep clause:** *"Keep everything else in the image exactly the same: the same framing, crop,
   camera angle, light and every other object."* Add *"Photorealistic."* for photos.
4. **Chain from the last output**, not from the original, so each edit builds on the one before.
5. **Prove it**: run `diff_check.py before after`. One object's edit should change only a few percent of pixels,
   in one place. If the heat map lights up everywhere, the edit was not local: say so, and redo it with a tighter prompt.

`nb3.py edit` adds the keep clause and runs the check for you.

## Recolour to an exact colour (proven: 2.42 %)

> Change only the coffee mug's color to exactly #FF6B35 (a bright orange). Keep everything else in the image exactly
> the same: the same framing, crop, camera angle, light, table and every other object. Photorealistic.

Template: `Change only the <object>'s color to exactly <#HEX> (<plain colour name>).` + keep clause.
Giving both the hex and a plain name helps: the model reads the words; the hex pins the shade. Check the result
with a colour picker; the shade under the scene's light will not be the flat hex everywhere (shadows are darker).

## Change a font by naming it (proven: 0.83 %)

> Change only the font of the words on the chalkboard sign to a bold, rounded retro serif font in the style of
> Cooper Black. Keep the same words, the same white color and the same position. <keep clause> Photorealistic.

Template: `Change only the font of the words on the <thing> to <description> in the style of <Font Name>. Keep the
same words, the same <colour> and the same position.` Describe the font as well as naming it ("bold, rounded retro
serif"): the description carries it when the name is not one the model knows.

## Translate the text in a picture (proven: 0.85 %, "FRESH COFFEE" -> "CAFÉ FRESCO")

> Translate only the words on the chalkboard sign into Spanish, keeping the same font, color, size and position on
> the sign. <keep clause> Photorealistic.

Read the new words yourself before you use the picture: the model chooses the translation.

## Remove something and draw what was behind it (proven: 2.56 %)

> Remove only the coffee mug from this photo and fill in the table surface and background that were hidden behind
> it, so it looks like the mug was never there. <keep clause> Photorealistic.

Name the surface that should continue ("the table surface", "the floor", "the wall") when you know it.

## A clean background plate (proven)

> Remove the coffee mug, the croissant and its plate, the potted plant and the chalkboard sign from this photo, and
> fill in the table and the background behind them so it looks like they were never there. Keep the framing, the
> light and everything else exactly the same.

This is the bottom layer when you split a picture into layers.

## Cut one object out, in place (proven: real RGBA PNG; 3 of 4 stayed exactly in place)

> Isolate only the coffee mug on a fully transparent background (PNG with an alpha channel). Keep the mug exactly as
> it looks in the photo, complete and uncropped, same size and position in the frame.

The words "PNG with an alpha channel" were enough to get a transparent PNG; no extra setting was needed. The croissant
cutout with the same wording came back 2.4x too big and re-centred, so **always run the position check**
(`nb3.py cutout` does; `restack.py` fixes it).

## Cut out and draw the hidden part (proven: the puppy's paws)

> Cut the whole puppy out onto a fully transparent background (PNG with an alpha channel), as a complete puppy that
> includes its paws and lower legs, which are hidden by the grass in the photo. Keep its fur, face, pose, size and
> position exactly the same, with every hair of the backlit fur intact and no green fringe.

Name the hidden part and what hides it, and name the fringe colour to avoid (green for grass, blue for sky). The
hidden part is **invented**: it is a good guess, not the real paws. Say so if the picture is evidence of anything.

## Make the test picture (proven)

> Generate a photorealistic photo of a small light-wood café table by a sunny window. On the table: a plain white
> ceramic coffee mug, a croissant on a small white plate, a little potted green plant, and a small black A-frame
> chalkboard sign with the hand-lettered words FRESH COFFEE in white chalk. Soft morning light, shallow depth of
> field, 50mm lens, portrait framing. The sign's words must be sharp and readable. No people, no logos.

> Generate a photorealistic photo of a fluffy golden retriever puppy sitting in tall green grass, backlit by warm
> late-afternoon sun with glowing rim light on its fur. The grass is tall and dense enough that it completely hides
> the puppy's paws and lower legs: no paw is visible anywhere. Portrait framing, shallow depth of field.

Both used `aspectRatio: "4:5"`.

## Recipe: make the café demo from the video

About 10 calls, roughly $0.45 at 1K. Each command prints its file and cost; the edits also print the change check.

```sh
N="python3 ~/.claude/skills/nano-banana-3/scripts/nb3.py"
$N generate "<the café prompt above>" --aspect 4:5 --name cafe_base
$N edit last "Change only the coffee mug's color to exactly #FF6B35 (a bright orange)"
$N edit last "Change only the font of the words on the chalkboard sign to a bold, rounded retro serif font in the style of Cooper Black. Keep the same words, the same white color and the same position"
$N edit last "Translate only the words on the chalkboard sign into Spanish, keeping the same font, color, size and position on the sign" --name cafe_spanish
$N remove cafe_spanish "the coffee mug"              # "lift it off and draw what was hiding behind it"
$N layers cafe_spanish "the chalkboard sign" "the potted plant" "the coffee mug" "the croissant and its plate"
```

A bare name like `cafe_spanish` means the picture saved with `--name cafe_spanish` in the output folder.

The `layers` step makes 5 calls (the clean background + 4 cutouts), lines every layer up with the picture and
re-stacks it: open `*_restack/restacked.png` and `restacked_diff.png`.
For a before/after slider like the video's, put the first and last pictures side by side in any slider tool; the
pictures line up pixel for pixel because the framing never moved.

## Google's patterns (from the guide, not yet tested by us)

**One-call layer split** (`nb3.py layers ... --one-call`): pass the input's `aspectRatio`, `thinkingLevel: HIGH`,
leave `background` unset:

> Decompose this image into 4 separate full-canvas registered layers, keeping every element at its EXACT original
> pixel coordinates and scale (do not re-center, enlarge, or crop any layer): (1) the clean, fully inpainted
> background with all foreground subjects and text removed, (2) the ... isolated at its exact original position and
> size on a transparent background, (3) ..., and (4) the '...' title lettering isolated at its exact original position
> and size on a transparent background.

Google's tips: name every layer (not "split into layers"); the background layer is re-drawn everywhere, so blend it
only inside a slightly enlarged mask of the removed objects if untouched pixels must stay exact; layers are pictures,
not editable text.

**Single cutout** with `background: "TRANSPARENT"`:

> Segment and extract only the red espresso machine onto a transparent background. Keep the object at its original
> canvas position, scale, lighting, and edge detail. Remove all other objects, shadows on the counter, and background.

**Point at it with a drawing** (two pictures: the clean original, then a copy with a red box drawn on it):

> Image 1 is the clean original photo. Image 2 has a red box around one specific bottle. Extract ONLY the bottle
> indicated by the red box from Image 1 onto a transparent background, keeping its original canvas position, scale,
> and glass highlights. Do not include the red box or any neighboring objects.

**Hard mask** (`nb3.py edit IMAGE "..." --mask mask.png`): a PNG exactly the picture's size, white where the edit may
happen. The prompt describes the change inside the white area:

> Replace the cracked blue mug inside the masked area with a matte terracotta ceramic mug with a carved leaf pattern,
> matching the soft workshop lighting.

**General** (Google's best practices): be hyper-specific; say what the picture is for; describe what you want
instead of what you do not ("an empty street" beats "no cars"); use camera words (wide-angle, macro, low angle);
for text in a picture, write the exact words in quotes.
