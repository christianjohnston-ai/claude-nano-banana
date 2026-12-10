# Nano Banana 3 API notes

Every fact here says where it came from and when. **LIVE** means we sent the request and looked at what came
back. **DOCS** means Google's documentation says so and we have not sent that exact request yet. Where the two
disagree, LIVE wins and the note says so. Re-check DOCS items before you rely on them; the model is new (released
2026-12-08) and pages change.

Sources (read 2026-12-10; each page also exists as plain markdown by adding `.md`):

- [G1] Image generation guide, generateContent version:
  https://aistudio.google.com/docs/image-generation?generate-content=true
- [G2] Model page: https://aistudio.google.com/docs/models/gemini-nano-banana-3
- [G3] generateContent API reference: https://aistudio.google.com/api-reference/generate-content/generate-content
- [G4] Pricing: https://aistudio.google.com/docs/pricing
- [G5] Rate limits: https://aistudio.google.com/docs/rate-limits
- [B1] Launch post: https://blog.google/innovation-and-ai/models-and-research/gemini-models/nano-banana-3/

## The model

| Fact | Value | Source |
|---|---|---|
| Model id | `gemini-nano-banana-3` (stable; no `-preview` alias) | LIVE 2026-12-09 (`GET /v1beta/models/gemini-nano-banana-3` = 200); DOCS [G2] |
| Released | 2026-12-08 | [B1] |
| Free tier | none: the key's Google Cloud project needs billing turned on | DOCS [G2][G4] |
| Inputs / outputs | text, images (and video) in; images and text out | DOCS [G2] |
| Watermark | SynthID in every image; our outputs also carry a C2PA manifest ("Created by Google Generative AI") | DOCS [G1]; LIVE (read from our files) |

## The request that works (LIVE, 12 of 12 calls, 2026-12-09)

```
POST https://generativelanguage.googleapis.com/v1beta/models/gemini-nano-banana-3:generateContent
header  x-goog-api-key: <key>
body    {"contents": [{"parts": [ {"inlineData": {"mimeType": "image/jpeg", "data": "<base64>"}},   <- optional input
                                   {"text": "<prompt>"} ]}],
         "generationConfig": {"responseModalities": ["TEXT", "IMAGE"],
                              "imageConfig": {"aspectRatio": "4:5"}}}
```

- Every call returned exactly one image, `finishReason: STOP`, in 7 to 24 seconds, with no retries.
- Output at `4:5` without `imageSize`: 895x1120 pixels (Google's 1K size for 4:5).
- Opaque results came back as `image/jpeg`; cutouts asked for "on a fully transparent background (PNG with an alpha
  channel)" came back as `image/png` with a real alpha channel (74 to 98 % of pixels fully transparent). We did not
  send any `background` field: the model's default (`AUTO`) reads the prompt.
- `usageMetadata` per call: 1,120 image output tokens (1K), about 40 to 100 text input tokens plus 1,120 per input
  image, and 573 to 2,630 "thoughts" tokens (the model plans before it draws).
- Use `v1beta`. Google says the newer fields below (`background`, `task`, `imageMetadata`) only exist there [G1].

## Fields (DOCS unless marked LIVE)

| Field | Values | Notes |
|---|---|---|
| `imageConfig.aspectRatio` | 1:1, 1:4, 1:8, 2:3, 3:2, 3:4, 4:1, 4:3, 4:5, 5:4, 8:1, 9:16, 16:9, 21:9 | LIVE for 4:5. [G1] When omitted, the output matches the input's size, or is 1:1 with no input. Google recommends passing the input's own ratio for edits and layers to prevent drift. |
| `imageConfig.imageSize` | `1K` (default), `2K`, `4K`, `8K` | [G1][G2]. 8K is listed in the guide but not in the general API reference [G3]: test before relying on it. 512 px is not supported on this model. |
| `imageConfig.background` | `AUTO` (default), `TRANSPARENT`, `OPAQUE` | [G1]. TRANSPARENT forces an RGBA PNG; TRANSPARENT + `image/jpeg` output = HTTP 400. Our live cutouts worked without it; through Higgsfield the transparent setting returned real RGBA (2026-12-10). |
| `imageConfig.task` | `UPSCALE`, `SVG_LAYERING` | [G1][G3]. See below. |
| `generationConfig.thinkingConfig.thinkingLevel` | `MINIMAL`, `MEDIUM` (default), `HIGH` | [G1]. Higher plans better for dense layouts and occlusions, slower. |
| `Part.imageMetadata.referenceType` | `BASE_IMAGE`, `MASK` | [G1][G3]. Hard-mask editing, see below. |
| Do not send | `maxOutputTokens` (can fail requests) [G1]; `numberOfImages` (a sibling Gemini image model rejected it with HTTP 400 for us; not documented for this one) | Vertex AI docs also say temperature/topP/topK/seed return 400 there. |

Pixel sizes by aspect ratio and tier [G1] (1K / 2K / 4K / 8K):
`1:1` 1024 / 2048 / 4096 / 8192 square; `4:5` 895x1120 / 1817x2272 / 3634x4544 / 7268x9088;
`9:16` 756x1344 / 1530x2720 / 3060x5440 / 6120x10880; `16:9` 1344x756 / 2720x1530 / 5440x3060 / 10880x6120;
`3:4` 864x1152 / 1752x2336 / 3504x4672 / 7008x9344; `4:3`, `5:4`, `3:2`, `2:3`, `21:9`, `1:4`, `4:1`, `1:8`, `8:1`: see [G1].

## Features and how to ask for them

| Feature | How | Status |
|---|---|---|
| Edit only one thing | Input image + a prompt that names only what changes + a keep-everything-else clause | LIVE: recolour to a hex, change a font, translate a sign; 0.83 to 2.42 % of pixels changed per edit |
| Chain edits | Send the previous output as the next input | LIVE (3 chained edits stayed local) |
| Remove and fill behind | "Remove X ... and fill in the surfaces and background that were hidden behind it" | LIVE |
| Clean background plate | Remove every object in one call | LIVE |
| Cutout in place | "Isolate only X on a fully transparent background (PNG with an alpha channel) ... same size and position" | LIVE, but 1 of 4 cutouts came back resized and moved: always check position (restack.py) |
| Cutout that draws hidden parts | "... complete, including its paws and lower legs, which are hidden by the grass" | LIVE (puppy) |
| Layer split in ONE call | Prompt "Decompose this image into N separate full-canvas registered layers, keeping every element at its EXACT original pixel coordinates and scale (do not re-center, enlarge, or crop any layer): (1) the clean, fully inpainted background ..., (2) ..." with `aspectRatio` = the input's, `thinkingLevel: HIGH`, background unset. Returns 3 to 6 images: layer 0 = background (JPEG), layers 1..N = RGBA PNGs. No `task` value; it is prompt-driven. | DOCS [G1], not yet tested by us |
| Several cutouts in one call | "Extract 3 separate full-canvas transparent cutouts ... returning one image per object in order: (1) ..." with `background: TRANSPARENT` | DOCS [G1] |
| Hard mask | Parts: `{inlineData: base, imageMetadata: {referenceType: "BASE_IMAGE"}}`, `{inlineData: mask, imageMetadata: {referenceType: "MASK"}}`, text. Mask = PNG (JPEG = 400), exactly the base image's pixel size, white (>127) = may change. Base image between 512x512 and the 2K budget. | DOCS [G1] |
| Point at an object by drawing | Send the clean original AND a copy with a red box/circle drawn on it; say "Image 2 has a red box around ..., extract ONLY that from Image 1" | DOCS [G1] |
| Reference images | Each picture is its own `inlineData` part; up to 14 in total; best fidelity up to 10 objects and 4 characters | DOCS [G1] |
| Upscale | Parts: images only (any text = 400). `imageConfig: {task: "UPSCALE", imageSize: "2K"/"4K"/"8K"}`, no `aspectRatio` (= 400). Default 2K. 8K needs a 2K-or-larger input (upscale to 2K first). One output per input. | DOCS [G1] |
| Layered SVG | `imageConfig: {task: "SVG_LAYERING", aspectRatio, imageSize}`; returns `image/svg+xml` (editable `<text>`, `<g>` groups) plus a flattened `image/png` preview, both as `inlineData`. Single turn only. | DOCS [G1]; the model's SVG output tested through Higgsfield (editable text, see below) |
| Thought images | With thinking on, the response can hold interim parts marked `thought: true`; skip them and use the rest | DOCS [G1] (nb3.py skips them) |

## Tested through Higgsfield (2026-12-10)

Higgsfield (a third-party app) runs `gemini-nano-banana-3` and exposes most of the same settings (`background`,
`resolution` 1k-8k, `thinking_level`, `output_format` incl. `svg`, a `mask`, reference images). We ran 8 jobs there.
This tests the **model**, not nb3.py's own calls to Google's API (those are the LIVE rows above).

| Test | Result |
|---|---|
| Edit with nb3.py's exact wording (recolour the mug to #FF6B35) | 2.55 % of pixels changed; 0.61 % outside the mug's box (PASS) |
| Remove with nb3.py's wording | 2.62 % changed; 0.15 % outside the mug's box (PASS) |
| `background: transparent` | real RGBA PNGs (84 to 87 % fully transparent) |
| Croissant cutout with Google's documented wording + `transparent` | came back 2.1x too big and moved 187/142 px: **the drift is not fixed by Google's wording or the field** |
| Croissant cutout with our wording + `transparent` | 2.3x too big, moved 225/184 px |
| Puppy cutout with nb3.py's `--complete` wording | RGBA, paws drawn, in place (3 px off) |
| 2K edit (`resolution: 2k`) | 1817x2272, exactly Google's 4:5 2K size; 3.14 % changed, 1.2 % outside the mug's box (a warmer bounce of light on the sill) |
| SVG output | a real SVG (2.8 MB): 2 editable `<text>` elements with the exact words asked for, 6 `<g>` groups, 2 embedded raster images, the font embedded |
| One-call layer split prompt | Higgsfield returned ONE image (the clean background). It shows only the first image of a job, so the split itself is still untested |

## Price (Google's own page)

[G4], read 2026-12-10, standard (non-batch) prices per 1M tokens: input $1.50; image output $30.00; text and
thinking output $7.50. Per output image: **1K $0.0336, 2K $0.0504, 4K $0.113, 8K $0.3402** (1,120 / 1,680 / 3,780 /
11,340 tokens). Batch is half. Each layer of a split and each upscaled picture is billed as an image.

Measured: our 12 calls at 1K on 2026-12-09 cost **$0.040 to $0.053 each ($0.52 in total)** once input and
thinking tokens are counted (e.g. 1,171 input + 1,120 image + 573 thinking tokens = $0.0397). nb3.py prints each call's cost from the token
counts Google returns and keeps a total in the ledger.

These per-image prices match the figures Fello AI (a third party) published at launch.

## Limits

- No free tier. Paid Tier 1: 100 requests/minute, 1,000 requests/day [G5].
- Inline pictures: the whole request must stay under 20 MB; PNG, JPEG, WebP, HEIC and HEIF are accepted inputs.
- Long jobs (layer splits, 4K/8K, SVG): Google says set a client timeout of 300 s or more. nb3.py uses 300 s.
- The model does not always return the number of images asked for [G1].

## Errors we have seen

| Error | Meaning | What to do |
|---|---|---|
| HTTP 403 `Spend cap breached for project ...` | The Google Cloud project hit the spend cap set on it (LIVE, 2026-12-10, on a project that worked the day before) | Raise the cap in AI Studio; nothing was made or billed |
| HTTP 400 on `numberOfImages` | Not a field for these models (LIVE, sibling model) | Leave it out |
