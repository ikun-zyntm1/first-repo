import os
from PIL import Image
from utils.watermark import apply_watermark

def test_apply_watermark_writes_and_changes(tmp_path):
    # Create a simple input image
    src = tmp_path / "input.png"
    dst = tmp_path / "output.png"

    img = Image.new("RGB", (200, 200), color=(128, 128, 128))
    img.save(src, format="PNG")

    apply_watermark(str(src), str(dst), text="AI-generated")

    assert os.path.exists(dst)

    # Verify the image content changed versus the flat gray input
    orig = Image.open(src).convert("RGB")
    water = Image.open(dst).convert("RGB")

    assert orig.size == water.size

    orig_pixels = list(orig.getdata())
    water_pixels = list(water.getdata())

    # There should be at least one pixel different where the watermark is drawn
    assert orig_pixels != water_pixels
