import io

from PIL import Image

from ..llm.base import DocInput


def ingest_image(data: bytes) -> DocInput:
    img = Image.open(io.BytesIO(data)).convert("RGB")
    buf = io.BytesIO()
    img.save(buf, format="PNG")  # normalise jpg/png so the vision call gets one format
    return DocInput(text=None, images=[buf.getvalue()])
