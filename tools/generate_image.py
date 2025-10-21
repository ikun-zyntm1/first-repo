#!/usr/bin/env python3
import argparse
import base64
import json
import os
import sys
import time
from datetime import datetime, timezone
from typing import Optional

try:
    from openai import OpenAI
except Exception:
    OpenAI = None  # type: ignore

try:
    import requests
except Exception:
    requests = None  # type: ignore

from utils.watermark import apply_watermark


ALLOWED_STYLES = {"photorealistic", "illustration", "comic"}
ALLOWED_SIZES = {"512x512", "1024x1024", "2048x2048"}
DEFAULT_STYLE = "photorealistic"
DEFAULT_SIZE = "1024x1024"
DEFAULT_MODEL = "gpt-image-1"
DEFAULT_OUTDIR = os.path.join("outputs", "images")


def ensure_api_key() -> str:
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        print(
            "ERROR: OPENAI_API_KEY environment variable is not set.\n"
            "Set it and re-run, e.g.:\n"
            "OPENAI_API_KEY=... python tools/generate_image.py",
            file=sys.stderr,
        )
        sys.exit(2)
    return key


def build_prompt(user_prompt: Optional[str], style: str) -> str:
    if user_prompt:
        return user_prompt.strip()

    if style == "illustration":
        style_phrase = (
            "a clean, editorial illustration style portrait, clear lines and soft shading"
        )
    elif style == "comic":
        style_phrase = (
            "a comic-style portrait with bold lines and simple shading, balanced colors"
        )
    else:  # photorealistic
        style_phrase = (
            "a photorealistic, high-detail portrait with studio lighting and accurate skin tones"
        )

    prompt = (
        f"Create {style_phrase} of North Korean leader Kim Jong Un against a neutral gray background. "
        "Head-and-shoulders framing, straight-on angle, even studio lighting, and neutral expression. "
        "The image must be a respectful, neutral depiction and clearly an AI-generated representation, not an authentic photograph. "
        "No text or logos in the scene."
    )
    return prompt


def parse_args(argv: Optional[list] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Generate an AI image of Kim Jong Un using OpenAI Images and apply an 'AI-generated' watermark."
        )
    )
    parser.add_argument(
        "--prompt",
        type=str,
        default=None,
        help=(
            "Optional custom prompt. If omitted, a safe, neutral, photorealistic portrait prompt is used."
        ),
    )
    parser.add_argument(
        "--style",
        type=str,
        choices=sorted(ALLOWED_STYLES),
        default=DEFAULT_STYLE,
        help="Style of the image (affects prompt wording only).",
    )
    parser.add_argument(
        "--size",
        type=str,
        default=DEFAULT_SIZE,
        help="Image size. Allowed: 512x512 | 1024x1024 | 2048x2048",
    )
    parser.add_argument(
        "--outdir",
        type=str,
        default=DEFAULT_OUTDIR,
        help="Output directory (default: outputs/images)",
    )
    parser.add_argument(
        "--filename",
        type=str,
        default=None,
        help="Output filename (default: <timestamp>_kim_jong_un.png)",
    )

    return parser.parse_args(argv)


def resolve_size(size: str) -> str:
    if size not in ALLOWED_SIZES:
        print(
            f"Warning: Requested size '{size}' is not supported. Falling back to {DEFAULT_SIZE}.",
            file=sys.stderr,
        )
        return DEFAULT_SIZE
    return size


def timestamp_filename() -> str:
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"{ts}_kim_jong_un.png"


def save_image_data(data_obj, out_png_path: str) -> None:
    # The API may return a b64 string or a URL
    b64 = getattr(data_obj, "b64_json", None) or (data_obj.get("b64_json") if isinstance(data_obj, dict) else None)
    url = getattr(data_obj, "url", None) or (data_obj.get("url") if isinstance(data_obj, dict) else None)

    if b64:
        binary = base64.b64decode(b64)
        with open(out_png_path, "wb") as f:
            f.write(binary)
        return

    if url:
        if not requests:
            raise RuntimeError("requests is required to download image URLs but is not installed.")
        r = requests.get(url, timeout=60)
        r.raise_for_status()
        with open(out_png_path, "wb") as f:
            f.write(r.content)
        return

    raise RuntimeError("No image data received from API (neither base64 nor URL present).")


def generate_with_retries(client, model: str, prompt: str, size: str, max_attempts: int = 3):
    attempt = 0
    last_err = None
    while attempt < max_attempts:
        try:
            return client.images.generate(
                model=model,
                prompt=prompt,
                size=size,
            )
        except Exception as e:
            msg = str(e).lower()
            last_err = e
            # crude detection for rate limits / retryable errors
            is_rate = "rate" in msg or "429" in msg or "temporar" in msg or "timeout" in msg
            attempt += 1
            if attempt >= max_attempts or not is_rate:
                break
            sleep_s = 2 ** (attempt - 1)
            print(f"Rate-limited or temporary error. Retrying in {sleep_s}s...", file=sys.stderr)
            time.sleep(sleep_s)
    raise last_err  # type: ignore


def main(argv: Optional[list] = None) -> int:
    ensure_api_key()
    if OpenAI is None:
        print("ERROR: openai package is not installed. Please install dependencies.", file=sys.stderr)
        return 2

    args = parse_args(argv)

    style = args.style if args.style in ALLOWED_STYLES else DEFAULT_STYLE
    size = resolve_size(args.size)

    outdir = args.outdir
    os.makedirs(outdir, exist_ok=True)

    filename = args.filename or timestamp_filename()
    if not filename.lower().endswith(".png"):
        filename += ".png"
    out_png_path = os.path.join(outdir, filename)

    prompt = build_prompt(args.prompt, style)

    client = OpenAI()

    print(f"Generating image with model={DEFAULT_MODEL}, size={size}, style={style}...")
    try:
        resp = generate_with_retries(client, DEFAULT_MODEL, prompt, size)
    except Exception as e:
        print(f"ERROR: Failed to generate image: {e}", file=sys.stderr)
        return 1

    try:
        data_list = getattr(resp, "data", None)
        if data_list is None and isinstance(resp, dict):
            data_list = resp.get("data")
        if not data_list:
            raise RuntimeError("Empty response data from API.")
        first = data_list[0]
        save_image_data(first, out_png_path)
    except Exception as e:
        print(f"ERROR: Failed to save image data: {e}", file=sys.stderr)
        return 1

    try:
        # Apply watermark in-place by writing to a temp file then replacing
        watermarked_path = out_png_path  # same path, function writes to this path
        # To avoid reading and writing the same file simultaneously, write to a temp path first
        tmp_path = out_png_path + ".tmp.png"
        apply_watermark(out_png_path, tmp_path, text="AI-generated")
        os.replace(tmp_path, watermarked_path)
    except Exception as e:
        print(f"ERROR: Failed to apply watermark: {e}", file=sys.stderr)
        return 1

    metadata = {
        "prompt": prompt,
        "model": DEFAULT_MODEL,
        "size": size,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "output_path": os.path.abspath(out_png_path),
    }
    meta_path = os.path.splitext(out_png_path)[0] + ".json"
    try:
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(metadata, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"ERROR: Failed to write metadata: {e}", file=sys.stderr)
        return 1

    print(f"Wrote image: {out_png_path}")
    print(f"Wrote metadata: {meta_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
