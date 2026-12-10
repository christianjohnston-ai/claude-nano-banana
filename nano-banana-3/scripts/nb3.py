#!/usr/bin/env python3
"""nb3.py - use Google's Nano Banana 3 image model (gemini-nano-banana-3) from the command line.

  generate "PROMPT"                      make a new picture from words
  edit IMAGE "WHAT CHANGES"              change only what you name (a keep-everything-else clause is added)
  cutout IMAGE "THE OBJECT"              that object alone on a transparent background (RGBA PNG), in place
  remove IMAGE "THE OBJECT(S)"           take things out and draw what was hiding behind them
  layers IMAGE "OBJECT" ["OBJECT" ...]   split into a clean background + one transparent layer per object,
                                         then line every layer up with the original and re-stack it (proof)
  upscale IMAGE [--size 2K|4K|8K]        enlarge without changing the content
  svg "PROMPT"                           a layered SVG with editable text, plus a PNG preview
  ledger                                 every call so far, with time and cost

IMAGE is a file path, or the word `last` for the newest picture this tool made in the output folder, so edits chain:
  nb3.py edit photo.jpg "Change only the mug's colour to #FF6B35."  then  nb3.py edit last "..."

The API key comes from the GEMINI_API_KEY environment variable, a .env file in the current folder, or
~/.nano-banana.env (run `nb3.py key` once to save it there without it showing on screen). It is never printed and
never written to the ledger. Every call is logged to <out>/ledger.jsonl BEFORE it is sent and again with its result.
Nothing is retried automatically: a failed or timed-out call may still have been billed, so read the ledger first.

Only the Python standard library is needed for the calls. The change check (after `edit` and `remove`) and the
layer line-up use Pillow and numpy:  python3 -m pip install --user pillow numpy
Facts about the API used here are in ../references/api-notes.md, with the page and date each came from.
"""
from __future__ import annotations

import argparse
import base64
import getpass
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
MODEL = os.environ.get("NB3_MODEL", "gemini-nano-banana-3")
# v1beta, not v1: imageConfig.background, imageConfig.task and Part.imageMetadata only exist there (Google's image
# generation guide, read 2026-12-10). Our plain edits also ran on v1beta (2026-12-09).
API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
KEY_FILE = Path.home() / ".nano-banana.env"
KEY_LINK = "https://aistudio.google.com/apikey"
TIMEOUT = 300  # Google: 4K/8K, layer splits and SVGs can take several minutes; set a client timeout of 300 s or more

# Google's own prices for gemini-nano-banana-3 (aistudio.google.com/docs/pricing, read 2026-12-10), per 1M tokens.
# An output image costs 1,120 tokens at 1K, 1,680 at 2K, 3,780 at 4K, 11,340 at 8K ($0.0336/$0.0504/$0.113/$0.3402);
# the model's thinking is billed as text output. Batch is half price (not used here).
PRICE_IN, PRICE_IMAGE_OUT, PRICE_TEXT_OUT = 1.50, 30.00, 7.50
IMAGE_TOKENS = {"1K": 1120, "2K": 1680, "4K": 3780, "8K": 11340}

# Aspect ratios Nano Banana 3 accepts, with the 1K size of each (Google's table, read 2026-12-10).
ASPECTS = {"1:1": (1024, 1024), "1:4": (512, 2048), "1:8": (352, 2816), "2:3": (832, 1248), "3:2": (1248, 832),
           "3:4": (864, 1152), "4:1": (2048, 512), "4:3": (1152, 864), "4:5": (895, 1120), "5:4": (1120, 895),
           "8:1": (2816, 352), "9:16": (756, 1344), "16:9": (1344, 756), "21:9": (1493, 640)}
SIZES = ("1K", "2K", "4K", "8K")

# The wording that kept chained edits local in our live tests (2026-12-09): name only what changes, then this.
KEEP = ("Keep everything else in the image exactly the same: the same framing, crop, camera angle, light and every "
        "other object.")
PHOTO = " Photorealistic."
# Google's wording for canvas-aligned cutouts and layers; our own early cutouts without it drifted (sign moved and
# shrank, croissant grew and re-centred), which is why `layers` also lines each layer up afterwards.
IN_PLACE = ("keeping every element at its EXACT original pixel coordinates and scale (do not re-center, enlarge, or "
            "crop any layer)")


# ----------------------------------------------------------------------------------------------------------- key
def find_key() -> tuple[str, str]:
    """Return (key, where it came from). Never print the key itself."""
    k = os.environ.get("GEMINI_API_KEY", "").strip()
    if k:
        return k, "the GEMINI_API_KEY environment variable"
    for f in (Path.cwd() / ".env", KEY_FILE):
        if f.is_file():
            for line in f.read_text(encoding="utf-8", errors="ignore").splitlines():
                line = line.strip()
                if line.startswith("export "):
                    line = line[7:].strip()
                if line.startswith("GEMINI_API_KEY="):
                    v = line.split("=", 1)[1].strip().strip('"').strip("'")
                    if v:
                        return v, str(f)
    sys.exit("No Gemini API key found.\n"
             f"  1. Make one at {KEY_LINK} (Nano Banana 3 has no free tier: the key's Google Cloud project needs billing on).\n"
             f"  2. In a Terminal window (not in a chat), run:  python3 {Path(__file__).resolve()} key\n"
             "     and paste the key when asked. It stays hidden and is saved to ~/.nano-banana.env.\n"
             "Never paste your key into a chat with an AI.")


def save_key() -> None:
    if not sys.stdin.isatty():
        sys.exit("Run this in a Terminal window so the key can be typed hidden:  python3 nb3.py key")
    k = getpass.getpass(f"Paste your Gemini API key (from {KEY_LINK}); it will not show: ").strip()
    if not re.fullmatch(r"[A-Za-z0-9_\-]{20,}", k):
        sys.exit("That does not look like an API key (expected 20+ letters, digits, - or _). Nothing was saved.")
    KEY_FILE.write_text(f"GEMINI_API_KEY={k}\n", encoding="utf-8")
    os.chmod(KEY_FILE, 0o600)
    print(f"Saved to {KEY_FILE} (only your user can read it). Test it with:  python3 nb3.py check")


# -------------------------------------------------------------------------------------------------- image files
def sniff(data: bytes) -> str:
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[4:12] in (b"ftypheic", b"ftypheix", b"ftypmif1", b"ftyphevc", b"ftypheif"):
        return "image/heic"
    raise ValueError("not a PNG, JPEG, WebP or HEIC picture")


def image_size(data: bytes) -> tuple[int, int] | None:
    """Width and height from the file header (PNG, JPEG, WebP), standard library only."""
    try:
        if data[:8] == b"\x89PNG\r\n\x1a\n":
            return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
        if data[:3] == b"\xff\xd8\xff":
            i = 2
            while i < len(data) - 9:
                if data[i] != 0xFF:
                    i += 1
                    continue
                marker = data[i + 1]
                if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    return int.from_bytes(data[i + 7:i + 9], "big"), int.from_bytes(data[i + 5:i + 7], "big")
                if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                    i += 2
                    continue
                i += 2 + int.from_bytes(data[i + 2:i + 4], "big")
        if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            if data[12:16] == b"VP8X":
                return 1 + int.from_bytes(data[24:27], "little"), 1 + int.from_bytes(data[27:30], "little")
            if data[12:16] == b"VP8 ":
                return int.from_bytes(data[26:28], "little") & 0x3FFF, int.from_bytes(data[28:30], "little") & 0x3FFF
            if data[12:16] == b"VP8L":
                b = int.from_bytes(data[21:25], "little")
                return (b & 0x3FFF) + 1, ((b >> 14) & 0x3FFF) + 1
    except Exception:
        return None
    return None


def png_has_alpha(data: bytes) -> bool:
    """True when a PNG can hold transparency (RGBA / grey+alpha colour type, or a tRNS chunk)."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return False
    if data[25] in (4, 6):
        return True
    return b"tRNS" in data[:4096]


def nearest_aspect(w: int, h: int) -> str:
    r = w / h
    return min(ASPECTS, key=lambda a: abs(math.log(r / (ASPECTS[a][0] / ASPECTS[a][1]))))


def read_input(path: Path) -> tuple[bytes, str]:
    data = path.read_bytes()
    mime = sniff(data)
    if mime == "image/heic" and shutil.which("sips"):
        # iPhone photos are HEIC. Google lists HEIC as an accepted input, but our tests only used JPEG/PNG and the
        # aspect-ratio match needs the size, so convert with macOS's built-in sips to be safe.
        tmp = Path(tempfile.mkdtemp()) / (path.stem + ".jpg")
        subprocess.run(["sips", "-s", "format", "jpeg", str(path), "--out", str(tmp)], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        data, mime = tmp.read_bytes(), "image/jpeg"
        print(f"(converted {path.name} from HEIC to JPEG)")
    if len(data) > 14 * 1024 * 1024:
        sys.exit(f"{path.name} is {len(data) // 1048576} MB; a request must stay under 20 MB in total. Make it smaller "
                 f"first (on a Mac: sips -Z 3000 \"{path}\" --out smaller.jpg).")
    return data, mime


# --------------------------------------------------------------------------------------------------- output dir
class Out:
    def __init__(self, folder: str):
        self.dir = Path(folder).expanduser().resolve()
        self.dir.mkdir(parents=True, exist_ok=True)
        self.ledger = self.dir / "ledger.jsonl"

    def log(self, rec: dict) -> None:
        with self.ledger.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    def records(self) -> list[dict]:
        if not self.ledger.exists():
            return []
        out = []
        for line in self.ledger.read_text(encoding="utf-8").splitlines():
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                pass
        return out

    def last_picture(self) -> Path:
        for rec in reversed(self.records()):
            for f in reversed(rec.get("files") or []):
                p = self.dir / f
                if p.exists() and p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
                    return p
        sys.exit(f"`last` means the newest picture made in {self.dir}, and there is none yet.")

    def next_name(self, command: str, label: str) -> str:
        n = 1 + sum(1 for r in self.records() if r.get("event") == "attempt")
        slug = re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")[:40] or command
        return f"{n:02d}_{command}_{slug}"


def resolve_image(arg: str, out: Out) -> Path:
    if arg == "last":
        return out.last_picture()
    p = Path(arg).expanduser()
    if not p.is_file() and not p.suffix:
        # A bare name given earlier with --name: find it in the output folder whatever extension the model chose.
        hits = [h for h in sorted(out.dir.glob(f"{arg}.*")) if h.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")]
        if hits:
            return hits[0].resolve()
    if not p.is_file():
        sys.exit(f"No picture at {p}")
    return p.resolve()


# ------------------------------------------------------------------------------------------------------- calling
def cost_of(usage: dict | None) -> float | None:
    """Dollars for one call from the token counts Google returns (prices above). None if usage is missing."""
    if not usage:
        return None
    img_out = sum(d.get("tokenCount", 0) for d in usage.get("candidatesTokensDetails", []) if d.get("modality") == "IMAGE")
    txt_out = usage.get("candidatesTokenCount", 0) - img_out + usage.get("thoughtsTokenCount", 0)
    inp = usage.get("promptTokenCount", 0)
    return round(inp * PRICE_IN / 1e6 + img_out * PRICE_IMAGE_OUT / 1e6 + max(txt_out, 0) * PRICE_TEXT_OUT / 1e6, 4)


def estimate(size: str, n_images: int = 1) -> float:
    return round(n_images * IMAGE_TOKENS.get(size, 1120) * PRICE_IMAGE_OUT / 1e6, 4)


def call(out: Out, command: str, name: str, parts: list, image_config: dict, inputs: list[str], prompt: str | None,
         thinking: str | None = None, modalities: tuple = ("TEXT", "IMAGE"), dry_run: bool = False) -> list[Path]:
    """One request, logged before and after, never retried. Returns the saved files (images first, in order)."""
    gen = {"responseModalities": list(modalities)}
    if image_config:
        gen["imageConfig"] = image_config
    if thinking:
        gen["thinkingConfig"] = {"thinkingLevel": thinking.upper()}
    body = {"contents": [{"parts": parts}], "generationConfig": gen}
    shown = json.loads(json.dumps(body))
    for p in shown["contents"][0]["parts"]:
        if "inlineData" in p:
            p["inlineData"]["data"] = f"<{len(p['inlineData']['data'])} base64 chars>"
    if dry_run:
        print(json.dumps({"url": API.format(model=MODEL), "body": shown}, indent=2))
        return []
    key, _ = find_key()
    t0 = time.time()
    attempt = {"ts": round(t0, 3), "event": "attempt", "command": command, "name": name, "model": MODEL,
               "inputs": inputs, "prompt": prompt, "generationConfig": gen}
    out.log(attempt)
    req = urllib.request.Request(API.format(model=MODEL), json.dumps(body).encode(),
                                 {"Content-Type": "application/json", "x-goog-api-key": key})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            resp = json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            err = json.loads(e.read()).get("error", {})
            msg = f"{err.get('status', '')}: {err.get('message', '')}"
        except Exception:
            msg = ""
        out.log({"ts": round(time.time(), 3), "event": "http_error", "name": name, "status": e.code, "message": msg[:500]})
        hint = ""
        if e.code == 403 and "spend cap" in msg.lower():
            hint = "\nYour Google project hit its spend cap. Raise it in AI Studio (Billing / spend cap), then try again."
        elif e.code in (401, 403):
            hint = f"\nThe key was refused. Check it at {KEY_LINK} and that billing is on for its project."
        elif e.code == 429:
            hint = "\nToo many requests for your tier right now. Wait a minute; nothing was made."
        sys.exit(f"HTTP {e.code} {msg}{hint}\n(logged in {out.ledger}; nothing was retried)")
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        out.log({"ts": round(time.time(), 3), "event": "no_response", "name": name, "error": str(e)[:300]})
        sys.exit(f"No answer from Google ({e}). The call may still have been made and billed: check the ledger "
                 f"({out.ledger}) and your usage page before you run it again.")

    cand = (resp.get("candidates") or [{}])[0]
    finish = cand.get("finishReason")
    files, texts = [], []
    # Skip "thought" parts: with thinking on, the model can return interim thought images that are not the answer.
    answer = [p for p in cand.get("content", {}).get("parts", []) if not p.get("thought")]
    img_parts = [p for p in answer if p.get("inlineData") or p.get("inline_data")]
    for i, p in enumerate(img_parts):
        d = p.get("inlineData") or p.get("inline_data")
        mime = d.get("mimeType") or d.get("mime_type") or "image/png"
        ext = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp", "image/svg+xml": ".svg"}.get(mime, ".bin")
        f = out.dir / (f"{name}{ext}" if len(img_parts) == 1 else f"{name}_{i}{ext}")
        f.write_bytes(base64.b64decode(d["data"]))
        files.append(f)
    texts = [p["text"] for p in answer if p.get("text")]
    usage = resp.get("usageMetadata")
    cost = cost_of(usage)
    out.log({"ts": round(time.time(), 3), "event": "result", "name": name, "finish": finish,
             "secs": round(time.time() - t0, 1), "files": [f.name for f in files],
             "mimes": [(p.get("inlineData") or p.get("inline_data")).get("mimeType") for p in img_parts],
             "text": " ".join(texts)[:500], "usage": usage, "cost_usd": cost,
             "block": (resp.get("promptFeedback") or {}).get("blockReason")})
    took = round(time.time() - t0, 1)
    if not files:
        why = (resp.get("promptFeedback") or {}).get("blockReason") or finish
        sys.exit(f"No picture came back (reason: {why}). Model said: {' '.join(texts)[:300] or '(nothing)'}\n"
                 "Reword the request (see references/prompt-patterns.md); nothing was retried.")
    for f in files:
        print(f"saved {f}")
    if texts:
        print("model note:", " ".join(texts)[:300])
    print(f"{took} s, cost ${cost:.4f} (from Google's token counts and price list)" if cost is not None else f"{took} s")
    return files


def image_part(data: bytes, mime: str, ref_type: str | None = None) -> dict:
    p = {"inlineData": {"mimeType": mime, "data": base64.b64encode(data).decode()}}
    if ref_type:
        p["imageMetadata"] = {"referenceType": ref_type}
    return p


def edit_config(data: bytes, args, background: str | None = None) -> dict:
    cfg = {}
    if getattr(args, "aspect", None) and args.aspect != "match":
        cfg["aspectRatio"] = args.aspect
    else:
        wh = image_size(data)
        if wh:
            # Google: matching the input's aspect ratio prevents drift. Unknown size -> let the model match it.
            cfg["aspectRatio"] = nearest_aspect(*wh)
    if getattr(args, "size", None):
        cfg["imageSize"] = args.size
    if background:
        cfg["background"] = background
    return cfg


def change_check(before: Path, after: Path, allowed_box: str | None = None) -> None:
    """Run diff_check if Pillow and numpy are installed; it is the proof that an edit stayed local."""
    try:
        sys.path.insert(0, str(HERE))
        import diff_check  # noqa: E402
    except SystemExit:
        print("(change check skipped: install Pillow and numpy to get it: python3 -m pip install --user pillow numpy)")
        return
    try:
        res = diff_check.compare(before, after, box=allowed_box)
    except Exception as e:  # a check must never lose the picture that was already paid for
        print(f"(change check failed: {e})")
        return
    print("change check: " + diff_check.report(res).replace("\n", "\n  "))


# ------------------------------------------------------------------------------------------------------ commands
def cmd_generate(args, out: Out) -> None:
    refs = []
    for r in args.ref or []:
        data, mime = read_input(Path(r).expanduser())
        refs.append(image_part(data, mime))
    if len(refs) > 14:
        sys.exit("Nano Banana 3 takes at most 14 reference pictures.")
    cfg = {"aspectRatio": args.aspect or "1:1"}
    if args.size:
        cfg["imageSize"] = args.size
    if args.transparent:
        cfg["background"] = "TRANSPARENT"
    name = args.name or out.next_name("generate", args.prompt[:40])
    call(out, "generate", name, refs + [{"text": args.prompt}], cfg, [str(r) for r in args.ref or []], args.prompt,
         args.thinking, dry_run=args.dry_run)


def cmd_edit(args, out: Out) -> None:
    src = resolve_image(args.image, out)
    data, mime = read_input(src)
    prompt = args.change.strip()
    if not args.no_keep:
        prompt = f"{prompt.rstrip('.')}. {KEEP}{'' if args.illustration else PHOTO}"
    parts = []
    if args.mask:
        mdata = Path(args.mask).expanduser().read_bytes()
        if sniff(mdata) != "image/png":
            sys.exit("The mask must be a PNG (white = may change, black = keep), the same size as the picture.")
        if image_size(mdata) != image_size(data):
            sys.exit(f"The mask is {image_size(mdata)} but the picture is {image_size(data)}; they must match exactly.")
        parts += [image_part(data, mime, "BASE_IMAGE"), image_part(mdata, "image/png", "MASK")]
    else:
        parts.append(image_part(data, mime))
    for r in args.ref or []:
        rdata, rmime = read_input(Path(r).expanduser())
        parts.append(image_part(rdata, rmime))
    parts.append({"text": prompt})
    name = args.name or out.next_name("edit", args.change[:40])
    files = call(out, "edit", name, parts, edit_config(data, args), [str(src)] + (args.ref or []), prompt,
                 args.thinking, dry_run=args.dry_run)
    if files and not args.no_check:
        change_check(src, files[0], args.allowed)


def cutout_prompt(what: str, hidden: str | None = None, standalone: bool = False) -> str:
    """The cutout wording. The in-place and `hidden` forms are the ones that worked live (2026-12-09); the standalone
    form is Google's documented wording for centred stickers/product shots (not yet tested by us)."""
    if standalone:
        return (f"Segment and extract only {what} onto a transparent background, centred as a standalone cutout. "
                "Keep its exact look, lighting and edge detail. Remove everything else, including shadows.")
    if hidden:
        return (f"Cut {what} out onto a fully transparent background (PNG with an alpha channel), complete, including "
                f"{hidden} in the photo. Keep its look, pose, size and position exactly the same, with every fine edge "
                "intact and no fringe of the old background colour.")
    return (f"Isolate only {what} on a fully transparent background (PNG with an alpha channel). Keep it exactly as it "
            "looks in the photo, complete and uncropped, same size and position in the frame.")


def report_alpha(files: list[Path]) -> None:
    for f in files:
        if f.suffix == ".png" and png_has_alpha(f.read_bytes()):
            print(f"{f.name}: real alpha channel (transparent background)")
        else:
            print(f"WARNING: {f.name} came back without transparency, so it is not a cutout. "
                  "See references/gotchas.md ('cutout came back opaque').")


def cmd_cutout(args, out: Out) -> None:
    src = resolve_image(args.image, out)
    data, mime = read_input(src)
    prompt = cutout_prompt(args.what, args.complete, args.standalone)
    if args.extra:
        prompt += " " + args.extra
    name = args.name or out.next_name("cutout", args.what)
    # Default: no `background` field. That is the request that returned real RGBA cutouts live (the model's AUTO
    # background reads the prompt). --force-transparent adds Google's documented background: "TRANSPARENT".
    files = call(out, "cutout", name, [image_part(data, mime), {"text": prompt}],
                 edit_config(data, args, background="TRANSPARENT" if args.force_transparent else None), [str(src)],
                 prompt, args.thinking, dry_run=args.dry_run)
    report_alpha(files)
    if files and not args.standalone and not args.no_check and files[0].suffix == ".png":
        try:
            sys.path.insert(0, str(HERE))
            import restack  # noqa: E402
            from PIL import Image  # noqa: E402
            fit = restack.align(Image.open(src).convert("RGB"), Image.open(files[0]).convert("RGBA"))
            moved = abs(fit["moved_x"]) + abs(fit["moved_y"])
            print(f"position check: the cutout sits {fit['moved_x']:+d} px across, {fit['moved_y']:+d} px down and at "
                  f"{fit['scale_vs_returned']:.0%} of the size it should be (match {fit['score']:.2f})"
                  + ("" if moved <= 3 and abs(fit["scale_vs_returned"] - 1) < 0.02 else
                     ". It drifted: use `restack.py` (or `layers`) to put it back before you stack it."))
        except SystemExit:
            print("(position check skipped: install Pillow and numpy)")
        except Exception as e:
            print(f"(position check failed: {e})")


def cmd_remove(args, out: Out) -> None:
    src = resolve_image(args.image, out)
    data, mime = read_input(src)
    what = args.what.strip().rstrip(".")
    plural = args.plural or "," in what or " and " in what
    prompt = (f"Remove {what} from this photo and fill in the surfaces and background that were hidden behind "
              f"{'them' if plural else 'it'}, so it looks like {'they were' if plural else 'it was'} never there. {KEEP}"
              f"{'' if args.illustration else PHOTO}")
    name = args.name or out.next_name("remove", what)
    files = call(out, "remove", name, [image_part(data, mime), {"text": prompt}], edit_config(data, args), [str(src)],
                 prompt, args.thinking, dry_run=args.dry_run)
    if files and not args.no_check:
        change_check(src, files[0])


def cmd_layers(args, out: Out) -> None:
    src = resolve_image(args.image, out)
    data, mime = read_input(src)
    objs = args.objects
    if not 2 <= len(objs) <= 5:
        # Google: one split returns 3 to 6 layers (background + 2 to 5 objects). For one object, use cutout + remove.
        sys.exit("Name 2 to 5 objects (one split = the background + 2 to 5 object layers). For a single object, run "
                 "`cutout` and `remove` instead.")
    base = args.name or out.next_name("layers", "-".join(objs)[:40])
    cost = estimate(args.size or "1K", len(objs) + 1)
    if args.one_call:
        # Google's documented single-request split (not yet tested by us): background first, then one RGBA layer per
        # named object. Leave `background` unset: TRANSPARENT would make the background layer see-through too.
        names = ", ".join(f"({i + 2}) {o} isolated at its exact original position and size on a transparent "
                          "background" for i, o in enumerate(objs))
        prompt = (f"Decompose this image into {len(objs) + 1} separate full-canvas registered layers, {IN_PLACE}: "
                  f"(1) the clean, fully inpainted background with {', '.join(objs)} removed, {names}.")
        print(f"1 call, {len(objs) + 1} layers (each billed as an image): about ${cost:.2f} plus thinking.")
        files = call(out, "layers", base, [image_part(data, mime), {"text": prompt}], edit_config(data, args),
                     [str(src)], prompt, args.thinking or "high", dry_run=args.dry_run)
        if not files:
            return
        if len(files) != len(objs) + 1:
            print(f"WARNING: asked for {len(objs) + 1} layers, got {len(files)}. The model does not always return the "
                  "count asked for; look at them before you use them.")
        plate, layer_files = files[0], files[1:]
    else:
        # The path proven live (2026-12-09): one call for the clean background, one cutout call per object.
        print(f"{len(objs) + 1} calls (a clean background + {len(objs)} cutouts): about ${cost:.2f} plus thinking.")
        listed = ", ".join(objs[:-1]) + " and " + objs[-1]
        prompt = (f"Remove {listed} from this photo, and fill in the surfaces and the background behind them so it "
                  "looks like they were never there. Keep the framing, the light and everything else exactly the same.")
        files = call(out, "layers", f"{base}_0_background", [image_part(data, mime), {"text": prompt}],
                     edit_config(data, args), [str(src)], prompt, args.thinking, dry_run=args.dry_run)
        layer_files = []
        for i, o in enumerate(objs, 1):
            p = cutout_prompt(o)
            slug = re.sub(r"[^a-z0-9]+", "-", o.lower()).strip("-")[:30]
            got = call(out, "layers", f"{base}_{i}_{slug}", [image_part(data, mime), {"text": p}],
                       edit_config(data, args), [str(src)], p, args.thinking, dry_run=args.dry_run)
            report_alpha(got)
            layer_files += got[:1]
        if args.dry_run:
            return
        plate = files[0]
    if args.no_restack:
        return
    try:
        sys.path.insert(0, str(HERE))
        import restack  # noqa: E402
    except SystemExit:
        print("(line-up and re-stack check skipped: install Pillow and numpy:  python3 -m pip install --user pillow numpy)")
        return
    restack.run(src, plate, layer_files, out.dir / f"{base}_restack", labels=objs[:len(layer_files)])


def cmd_upscale(args, out: Out) -> None:
    src = resolve_image(args.image, out)
    data, mime = read_input(src)
    size = args.size or "2K"
    name = args.name or out.next_name("upscale", f"{src.stem}-{size}")
    # Google's rules: pictures only (any text part -> HTTP 400), no aspectRatio (-> 400), 8K needs a 2K-or-larger input.
    files = call(out, "upscale", name, [image_part(data, mime)], {"task": "UPSCALE", "imageSize": size}, [str(src)],
                 None, None, modalities=("IMAGE",), dry_run=args.dry_run)
    for f in files:
        wh = image_size(f.read_bytes())
        if wh:
            print(f"{f.name}: {wh[0]}x{wh[1]}")


def cmd_svg(args, out: Out) -> None:
    cfg = {"task": "SVG_LAYERING", "aspectRatio": args.aspect or "3:4"}
    if args.size:
        cfg["imageSize"] = args.size
    name = args.name or out.next_name("svg", args.prompt[:40])
    files = call(out, "svg", name, [{"text": args.prompt}], cfg, [], args.prompt, args.thinking, dry_run=args.dry_run)
    if files and not any(f.suffix == ".svg" for f in files):
        print("WARNING: no SVG came back, only a picture. See references/gotchas.md.")


def cmd_ledger(args, out: Out) -> None:
    recs = out.records()
    if not recs:
        print(f"No calls yet in {out.dir}")
        return
    total, n = 0.0, 0
    for r in recs:
        if r.get("event") == "attempt":
            n += 1
            print(f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(r['ts']))}  {r['command']:8s} {r['name']}")
        elif r.get("event") == "result":
            total += r.get("cost_usd") or 0
            print(f"    -> {', '.join(r.get('files') or []) or 'no picture'}  {r.get('secs')} s  ${r.get('cost_usd') or 0:.4f}")
        else:
            print(f"    -> {r.get('event')}: {r.get('status', '')} {r.get('message', r.get('error', ''))[:120]}")
    print(f"{n} calls, ${total:.4f} by Google's token counts")


def cmd_check(args, out: Out) -> None:
    key, where = find_key()
    req = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}",
                                 headers={"x-goog-api-key": key})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            meta = json.loads(r.read())
        print(f"key from {where}: OK, model {meta.get('name')} is available (this check is free).")
        print("Note: a key can see the model and still be refused when making pictures if billing is off.")
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read()).get("error", {}).get("message", "")
        except Exception:
            msg = ""
        sys.exit(f"key from {where}: HTTP {e.code} {msg}")


# ----------------------------------------------------------------------------------------------------------- cli
def main() -> None:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--out", default="nano-banana-out", help="output folder (default ./nano-banana-out)")
    common.add_argument("--name", help="file name for the result, without extension")
    common.add_argument("--dry-run", action="store_true", help="print the request instead of sending it (free)")
    sizing = argparse.ArgumentParser(add_help=False)
    sizing.add_argument("--size", choices=SIZES, help="output resolution (default 1K; 1K $0.034, 2K $0.050, 4K $0.113, 8K $0.340)")
    sizing.add_argument("--thinking", choices=("minimal", "medium", "high"), help="how hard the model plans (default medium)")
    editing = argparse.ArgumentParser(add_help=False)
    editing.add_argument("--aspect", choices=list(ASPECTS) + ["match"], help="output shape (default: match the input)")
    editing.add_argument("--illustration", action="store_true", help="the picture is not a photo (drops 'Photorealistic')")

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)

    p = sub.add_parser("generate", parents=[common, sizing], help="make a new picture from words")
    p.add_argument("prompt")
    p.add_argument("--aspect", choices=list(ASPECTS), help="output shape (default 1:1)")
    p.add_argument("--ref", action="append", help="a reference picture (repeat, up to 14)")
    p.add_argument("--transparent", action="store_true", help="transparent background for stickers and icons (Google's documented background=TRANSPARENT; the model honoured it through Higgsfield, 2026-12-10)")
    p.set_defaults(func=cmd_generate)

    p = sub.add_parser("edit", parents=[common, sizing, editing], help="change only what you name")
    p.add_argument("image", help="picture file, or `last`")
    p.add_argument("change", help='what changes, e.g. "Change only the mug\'s colour to exactly #FF6B35"')
    p.add_argument("--ref", action="append", help="extra reference picture (a logo, a product), repeat up to 13")
    p.add_argument("--mask", help="PNG the same size as the picture: white = may change, black = keep")
    p.add_argument("--allowed", help="for the change check: the box the edit may touch, x0,y0,x1,y1 (pixels or %%)")
    p.add_argument("--no-keep", action="store_true", help="do not add the keep-everything-else clause")
    p.add_argument("--no-check", action="store_true", help="skip the change check")
    p.set_defaults(func=cmd_edit)

    p = sub.add_parser("cutout", parents=[common, sizing, editing], help="one object on a transparent background")
    p.add_argument("image", help="picture file, or `last`")
    p.add_argument("what", help='the object, described exactly: "the orange coffee mug"')
    p.add_argument("--complete", metavar="HIDDEN_PARTS",
                   help='also draw what the photo hides, e.g. "its paws and lower legs, which are hidden by the grass"')
    p.add_argument("--standalone", action="store_true", help="centred sticker/product cutout instead of in place "
                   "(Google's documented wording; not yet tested by us)")
    p.add_argument("--force-transparent", action="store_true", help="also send imageConfig.background=TRANSPARENT "
                   "(documented by Google; returned real RGBA through Higgsfield; our cutouts did not need it)")
    p.add_argument("--extra", help="more instructions to add to the cutout prompt")
    p.add_argument("--no-check", action="store_true", help="skip the position check")
    p.set_defaults(func=cmd_cutout)

    p = sub.add_parser("remove", parents=[common, sizing, editing], help="take things out, fill what was behind")
    p.add_argument("image", help="picture file, or `last`")
    p.add_argument("what", help='what to remove: "the coffee mug"')
    p.add_argument("--plural", action="store_true", help="several things are removed")
    p.add_argument("--no-check", action="store_true", help="skip the change check")
    p.set_defaults(func=cmd_remove)

    p = sub.add_parser("layers", parents=[common, sizing, editing], help="background + one layer per object, lined up")
    p.add_argument("image", help="picture file, or `last`")
    p.add_argument("objects", nargs="+", help='each object to lift out, back to front: "the chalkboard sign" "the mug"')
    p.add_argument("--one-call", action="store_true", help="Google's single-request layer split (documented, not yet "
                   "tested by us) instead of the proven background + one cutout per object")
    p.add_argument("--no-restack", action="store_true", help="skip the line-up and re-stack check")
    p.set_defaults(func=cmd_layers)

    p = sub.add_parser("upscale", parents=[common], help="enlarge without changing the content")
    p.add_argument("image", help="picture file, or `last`")
    p.add_argument("--size", choices=("2K", "4K", "8K"), help="target (default 2K; 8K needs a 2K or bigger input)")
    p.set_defaults(func=cmd_upscale)

    p = sub.add_parser("svg", parents=[common, sizing], help="layered SVG with editable text + PNG preview")
    p.add_argument("prompt")
    p.add_argument("--aspect", choices=list(ASPECTS), help="output shape (default 3:4)")
    p.set_defaults(func=cmd_svg)

    p = sub.add_parser("ledger", parents=[common], help="list every call and what it cost")
    p.set_defaults(func=cmd_ledger)
    p = sub.add_parser("check", parents=[common], help="test the key (free)")
    p.set_defaults(func=cmd_check)
    p = sub.add_parser("key", help="save your API key, hidden, to ~/.nano-banana.env")
    p.set_defaults(func=lambda a, o: save_key())

    args = ap.parse_args()
    out = Out(getattr(args, "out", "nano-banana-out")) if args.command != "key" else None
    args.func(args, out)


if __name__ == "__main__":
    main()
