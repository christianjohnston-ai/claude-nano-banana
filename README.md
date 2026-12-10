# claude-nano-banana

A free skill that teaches Claude to master Google's **Nano Banana 3**: change only the thing you point at, recolour
it to an exact hex, swap a font by name, translate a sign, cut anything out onto a transparent background, pull a
picture apart into layers, and **prove** that nothing else moved.

![A café photo edited three times: the mug turned #FF6B35 orange, the sign's font changed, the sign translated into Spanish](examples/previews/chain.jpg)

## Install

Paste this line into Claude Code:

```text
Clone https://github.com/christianjohnston-ai/claude-nano-banana into ~/claude-nano-banana (git pull if it is already there), read its README.md, and copy its nano-banana-3 folder into ~/.claude/skills/ without overwriting a skill I already have. Then check that python3 can import PIL and numpy, and install them if it cannot.
```

Or do it by hand:

```sh
git clone https://github.com/christianjohnston-ai/claude-nano-banana.git ~/claude-nano-banana

# Claude Code
mkdir -p ~/.claude/skills
test -e ~/.claude/skills/nano-banana-3 || cp -R ~/claude-nano-banana/nano-banana-3 ~/.claude/skills/

# Codex (optional)
mkdir -p ~/.agents/skills
test -e ~/.agents/skills/nano-banana-3 || cp -R ~/claude-nano-banana/nano-banana-3 ~/.agents/skills/

# The checks that prove an edit stayed local need two Python libraries
python3 -m pip install --user pillow numpy
```

If pip says `externally-managed-environment`, run `brew install pillow numpy` instead. If Claude does not see the
skill yet, restart it.

## Get a Gemini API key (about 2 minutes)

1. Go to https://aistudio.google.com/apikey and click **Create API key**.
2. Nano Banana 3 has **no free tier**: turn on billing for the key's project when AI Studio asks. Setting a monthly
   spend cap there is a good idea.
3. Open the **Terminal** app (not a chat with an AI) and run:

   ```sh
   python3 ~/.claude/skills/nano-banana-3/scripts/nb3.py key
   ```

   Paste the key when asked. It stays hidden and is saved in `~/.nano-banana.env`, readable only by you.
   (Already use a `GEMINI_API_KEY` environment variable? That works too.)
4. Check it (free): `python3 ~/.claude/skills/nano-banana-3/scripts/nb3.py check`

Never paste your API key into a chat with Claude or any other AI.

## Use

Say this to Claude Code (put in your own picture's path):

```text
Use nano-banana-3 on ~/Desktop/cafe.jpg: change only the mug to exactly #FF6B35, then change the sign's font to Cooper Black, then translate the sign into Spanish. Prove each edit only changed what I asked.
```

```text
Use nano-banana-3 to split ~/Desktop/desk.jpg into layers: the background, the laptop, the mug and the plant. Put every layer back exactly where it belongs and show me the rebuilt picture.
```

```text
Use nano-banana-3 to cut the dog out of ~/Desktop/dog-in-grass.jpg onto a transparent background, complete with the paws the grass is hiding.
```

Or: `Make the café demo from the video with nano-banana-3.` In Codex, start with `$nano-banana-3`.

Claude picks the right operation, words the edit so nothing else moves, chains the edits, and after each one shows
you how much of the picture changed and where.

## What it does, with real results

Every picture below came from real Nano Banana 3 calls (Dec 9, 2026; 12 calls, 12 pictures, no retries). The files
are in [examples/](examples/), each with its prompt.

**Only what you name changes.** Each edit was checked against the picture before it. Red marks every pixel that
visibly changed (moved more than 30 out of 255):

![Heat maps: red only on the mug, then only on the sign's letters, then only on the sign's words](examples/previews/proof.jpg)

| Edit | Pixels changed |
|---|---|
| Mug recoloured to #FF6B35 | 2.42 % (the mug, plus a faint orange bounce of light on the window sill) |
| Sign font changed to a Cooper Black style | 0.83 % |
| Sign translated, FRESH COFFEE to CAFÉ FRESCO | 0.85 % |
| Mug removed, table and wall drawn in behind it | 2.56 % |

**Lift an object off and draw what was behind it, or cut it out with real transparency:**

![The café, the same café with the mug gone and the table filled in, and the mug alone on a transparent background](examples/previews/lift.jpg)

**Pull a picture apart into layers and put it back together.** A clean background plus one transparent layer per
object. Nano Banana 3 draws each layer, so a layer can come back moved or resized. In this test the croissant came
back 2.4 times too big and re-centred, and it did the same in two more tries, even with Google's own recommended
wording. The skill finds where every layer really belongs and puts it back. The rebuilt
picture then differs from the original in 6.6 % of its pixels, against 19.1 % with the layers stacked as returned
(what is left is mostly the shadows the layers do not carry).

![Original, clean background, the four layers, the rebuilt picture](examples/previews/layers.jpg)

**Draw what the photo never showed.** The puppy's paws were hidden by the grass; the cutout includes them:

![A puppy in tall grass, and the same puppy cut out with paws drawn in](examples/previews/puppy.jpg)

## What it costs

Google charges per picture (pricing page, read Dec 10, 2026): **1K $0.0336, 2K $0.0504, 4K $0.113, 8K $0.3402**,
plus a little for the words you send and the model's thinking. Our test calls at 1K cost **$0.040 to $0.053
each**. The café demo is about 10 calls (about $0.45). Splitting a picture into layers takes one call per object plus
one. Every call is logged with its cost; ask Claude "what has nano banana cost me" or run
`python3 ~/.claude/skills/nano-banana-3/scripts/nb3.py ledger`. (Fello AI published the same per-picture prices at
launch.)

## Good to know

- Hidden parts (paws, the wall behind a mug) are invented by the model, not recovered. Treat them as a good guess.
- Every picture Nano Banana 3 makes carries Google's invisible SynthID watermark and content credentials.
- Faces: early users report that the model can warp faces. Check people closely, and only edit photos of people who
  agreed to it.
- Some features Google documents for this model are included but marked "not yet tested by us": the one-call layer
  split, hard masks and upscaling. The skill tells Claude to check those results before trusting them. The
  transparent-background setting, 2K output and SVG output with editable text were tested through Higgsfield, which
  runs the same model.
- Nothing is retried automatically, so a failed call never charges you twice.

## What is in this repository

- `nano-banana-3/` is the skill:
  - `SKILL.md`
  - `scripts/nb3.py`, every operation; Python standard library only for the calls
  - `scripts/diff_check.py`, the proof that an edit stayed local
  - `scripts/restack.py`, which lines layers up and rebuilds the picture
  - `references/`: the API notes with sources and dates, the prompts that worked, and the gotchas
  - `agents/openai.yaml` for Codex
- `examples/` holds the real pictures above and the prompts that made them. The skill does not need them to run.

MIT licensed, see [LICENSE](LICENSE). Not affiliated with Google. Nano Banana and Gemini are Google's names for its
models.
