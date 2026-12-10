# Gotchas: what goes wrong with Nano Banana 3, and what to do

Each entry: what you see, why it happens, what to do. "Measured" means we saw it in our own calls (2026-12-09/10).

## A cutout came back moved or resized, even though you asked for "same size and position"

**Symptom:** stacked back on the picture, a layer sits in the wrong place or at the wrong size. Measured: of 4
cutouts from one café photo, 3 came back exactly in place, and the croissant came back 2.4x too big and re-centred.
We asked for the croissant twice more (through Higgsfield, 2026-12-10), once with Google's own documented wording and
`background: TRANSPARENT`: it came back 2.1x and 2.3x too big both times. Better wording does not fix it.
**Why:** the model draws every layer; it does not copy pixels. "Same position" is a request, not a guarantee. A small
object on a plate seems to get "presented" like a product shot.
**Fix:** never stack layers blind. `nb3.py cutout` prints a position check; `restack.py` (and `nb3.py layers`) find
each layer's real position and scale on the original and put it back. On known moves the line-up is accurate to
1 px; on a layer the model re-drew in a new shape (the croissant) it lands within about 10 to 15 px, because the
shape itself is different. Look at `restacked_diff.png`.

## Layers lose their shadows, so stacked objects look like they float

**Symptom:** the rebuilt picture has no shadow under the mug or the plate. Reported at launch (layer splits drop
cast shadows) and measured in our re-stack: the largest remaining differences are the missing shadows.
**Why:** the background plate is drawn with the objects (and their shadows) removed, and cutouts usually leave
shadows out.
**Fix:** if you only need the picture back with one change, edit the original instead of re-stacking. If you need
layers, ask for the shadow on the object's layer ("the coffee mug with its soft contact shadow, isolated on a
transparent background": Google uses this wording; not yet tested by us), or paint a soft shadow in your editor.

## "Only the mug changed", but every pixel moved a little

**Symptom:** `diff_check.py` reports a small average shift everywhere (about 3/255 in our chain) on top of the real
edit.
**Why:** each edit redraws the whole picture and re-encodes it as JPEG.
**Fix:** that is normal and invisible; the check counts only pixels that moved more than 30/255. If untouched areas
must stay byte-for-byte identical (a product photo for a store, a legal record), paste the original back everywhere
outside the edited area in an editor; Google suggests the same for layer backgrounds.

## An edit spread further than you asked

**Symptom:** the heat map lights up in places you did not name, or the verdict says WIDE. Reported at launch: a
recolour that "lost every flower" in the picture.
**Why:** a vague or long prompt gives the model room; it also re-plans the scene when the edit is big.
**Fix:** one change per call, named exactly, keep clause at the end (see prompt-patterns.md). Chain several small
edits rather than one big one. For a hard boundary, give a mask (`--mask`, Google's documented feature) or draw a red
box on a copy and send both pictures.

## Hidden parts are invented

**Symptom:** the puppy has paws, the background behind the mug has a wood grain: none of it was in the photo.
**Why:** that is the feature. The model draws what was most likely there.
**Fix:** treat it as a good guess. Never present an invented part as a record of what was really there.

## The shape changed when you asked for a different aspect ratio

**Symptom:** the edited picture is cropped or stretched, or the diff check says "the picture size changed".
**Why:** the output is drawn at the aspect ratio you ask for; a different one forces a new framing.
**Fix:** for edits, send the input's own ratio (nb3.py picks the closest of the 14 allowed ratios automatically).
Odd shapes (a 3:1 panorama) have no exact match; crop the input to an allowed ratio first if the framing matters.

## Opaque results are JPEG, transparent ones PNG

**Symptom:** a script that expects `.png` breaks, or you save JPEG bytes into a `.png` file.
**Why:** measured: opaque outputs came back `image/jpeg`, cutouts `image/png`. Google: TRANSPARENT background with
JPEG output is an error (HTTP 400).
**Fix:** read `mimeType` from each returned part (nb3.py names files by it).

## A cutout came back opaque

**Symptom:** the "cutout" has a white or grey background, `nb3.py` prints a WARNING.
**Why:** with no `background` setting the model decides from the prompt; a prompt that does not say "fully
transparent background (PNG with an alpha channel)" may get an opaque picture.
**Fix:** use the cutout wording in prompt-patterns.md, or add `--force-transparent` (sends Google's documented
`background: "TRANSPARENT"`). Do not retry blindly: change the wording or the setting first.

## HTTP 403 "Spend cap breached for project ..."

**Symptom:** every call fails with 403, even one that worked the day before. Measured 2026-12-10.
**Why:** the Google Cloud project behind your key has a monthly spend cap, and it has been reached.
**Fix:** raise or remove the cap for that project in Google AI Studio (or Google Cloud billing). Nothing was made or
billed by the refused call.

## HTTP 400 after copying a parameter from older Gemini image docs

**Symptom:** a request with `numberOfImages`, `maxOutputTokens`, or an old safety setting fails.
**Why:** those belong to other models or other APIs. A sibling Gemini image model rejected `numberOfImages` with 400
for us; Google says `maxOutputTokens` can break image requests on this model.
**Fix:** use only the fields in api-notes.md. The model also does not promise the number of images you ask for.

## A call timed out, and you want to run it again

**Symptom:** "No answer from Google".
**Why:** big jobs (4K/8K, layer splits, SVG) can take minutes; a timed-out call may still have finished and been billed.
**Fix:** look at the ledger (`nb3.py ledger`) and your usage page first. nb3.py never retries on its own.

## Upscale returns HTTP 400

**Why (Google's rules):** an upscale request must contain pictures only (any text part = 400), must not set
`aspectRatio` (= 400), and 8K needs an input that is already 2K or larger.
**Fix:** `nb3.py upscale` sends the right shape; for 8K from a 1K picture, upscale to 2K first, then to 8K.

## Faces and photos of people

**Symptom (reported at launch):** faces get warped; the model is weaker on real photos than on generated ones;
filters are stricter than older models.
**Why:** not known; we did not test faces.
**Fix:** check faces closely at full size before you use a result. Only edit photos of people who agreed to it, and
never make a picture that could pass as a real record of something that did not happen.

## Text in pictures

**Symptom:** a translated sign reads well but says something slightly different.
**Why:** the model chooses the words.
**Fix:** read every word of generated text before you publish. Put the exact words in quotes in the prompt.

## Colour under light is not the flat hex

**Symptom:** a colour picker on the recoloured mug shows a range of oranges, not exactly #FF6B35.
**Why:** the model keeps the scene's light and shadow, which is what makes it look real.
**Fix:** check the lit side of the object. If you need a flat brand colour (a logo, a graphic), do that part in a
design tool.

## SVG output is big and not all vector

**Symptom:** the SVG is several MB and parts of it are pictures, not shapes.
**Why:** measured through Higgsfield (2026-12-10): a poster SVG was 2.8 MB, with its 2 lines of text as real editable
`<text>` elements and 6 groups, but 2 embedded raster images and an embedded font.
**Fix:** edit the words freely in any SVG editor; treat the artwork parts as pictures. Use the PNG preview to check it.

## A third-party app shows only one picture from a layer split

**Symptom:** you send the one-call layer split prompt through an app other than Google's API and get one picture back:
the clean background.
**Why:** the split returns several images in one response; some apps show only the first. Measured on Higgsfield
(2026-12-10).
**Fix:** use `nb3.py layers` against Google's API (it saves every returned image), or the default proven path
(background + one cutout per object).

## Installing Pillow fails with "externally-managed-environment"

**Why:** Homebrew's Python blocks `pip install` outside a virtual environment.
**Fix:** `brew install pillow numpy`, or `python3 -m pip install --user --break-system-packages pillow numpy`, or
use a virtual environment. Only `diff_check.py`, `restack.py` and the automatic checks need them; the API calls do not.

## Re-stacked layers are in the wrong front-to-back order

**Why:** `restack.py --order auto` puts things lower in the frame in front (usually nearer the camera). A hanging lamp
or a tall object behind a short one breaks that guess.
**Fix:** `--order given` and list the layers back to front.
