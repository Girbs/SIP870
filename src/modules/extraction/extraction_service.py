import json
import asyncio

from io import BytesIO
from pathlib import Path
from typing import Any

import pymupdf
from PIL import Image

from src.infrastructure.ai.invoice_model import InvoiceModel
from src.infrastructure.storage.local_storage import LocalStorage


class ExtractionService:

    def __init__(
        self,
        invoice_model: InvoiceModel,
        storage: LocalStorage
    ):

        self.invoice_model = invoice_model
        self.storage = storage

    async def extract_invoice(
        self,
        storage_key: str
    ) -> dict[str, Any]:

        return await asyncio.to_thread(
            self._extract_invoice,
            storage_key
        )

    def _extract_invoice(
        self,
        storage_key: str
    ) -> dict[str, Any]:

        file_content = self.storage.read(storage_key)

        image = self.prepare_image(
            storage_key,
            file_content
        )

        raw_output = self.invoice_model.extract(image)

        return self.parse_output(raw_output)

    def prepare_image(
        self,
        file_name: str,
        file_content: bytes
    ) -> Image.Image:

        extension = Path(file_name).suffix.lower()

        if extension == ".pdf":

            with pymupdf.open(
                stream=file_content,
                filetype="pdf"
            ) as document:

                if len(document) != 1:
                    raise ValueError(
                        "Only single-page invoices are supported."
                    )

                pixmap = document[0].get_pixmap(
                    dpi=150,
                    colorspace=pymupdf.csRGB,
                    alpha=False
                )

                return Image.frombytes(
                    "RGB",
                    (pixmap.width, pixmap.height),
                    pixmap.samples
                )

        with Image.open(BytesIO(file_content)) as image:

            return image.convert("RGB")

    def parse_output(
        self,
        raw_output: str
    ) -> dict[str, Any]:

        result = json.loads(raw_output)

        if not isinstance(result, dict):

            raise ValueError(
                "The model output must be a JSON object."
            )

        return result