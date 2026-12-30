"""Small, metadata-free previews for stored chat images."""
from io import BytesIO
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_PREVIEW_PIXELS = 25_000_000


def make_thumbnail(data: bytes) -> bytes | None:
    try:
        with Image.open(BytesIO(data)) as image:
            if image.width * image.height > MAX_PREVIEW_PIXELS:
                return None
            # Decode only the first frame of animated images.
            image.thumbnail((480, 320))
            preview = ImageOps.exif_transpose(image).convert("RGB")
            output = BytesIO()
            preview.save(output, format="JPEG", quality=80)
            return output.getvalue()
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        return None
