import os
import logging
import threading

from pathlib import Path

import torch
from PIL import Image

from transformers import (
    AutoProcessor,
    Qwen2_5_VLForConditionalGeneration
)

from dotenv import load_dotenv


load_dotenv()

logger = logging.getLogger(__name__)


class InvoiceModel:

    def __init__(self, model_path: str | None = None):

        self.model_path = Path(
            model_path or os.environ["INVOICE_MODEL_PATH"]
        ).resolve()

        self.device = (
            "mps"
            if torch.backends.mps.is_available()
            else "cpu"
        )

        self.model = None
        self.processor = None
        self.prompt = None

        self._lock = threading.Lock()

    def load(self) -> None:

        if self.model is not None:
            return

        logger.info(
            "Loading invoice model on %s",
            self.device
        )

        prompt = (
            self.model_path / "extraction_prompt.txt"
        ).read_text(encoding="utf-8")

        processor = AutoProcessor.from_pretrained(
            str(self.model_path),
            local_files_only=True
        )

        model = Qwen2_5_VLForConditionalGeneration.from_pretrained(
            str(self.model_path),
            dtype=torch.bfloat16,
            local_files_only=True
        )

        model.to(self.device)
        model.eval()

        self.prompt = prompt
        self.processor = processor
        self.model = model

        logger.info("Invoice model loaded successfully")

    def extract(self, image: Image.Image) -> str:

        with self._lock:

            self.load()

            messages = [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image",
                            "image": image.convert("RGB")
                        },
                        {
                            "type": "text",
                            "text": self.prompt
                        }
                    ]
                }
            ]

            inputs = self.processor.apply_chat_template(
                messages,
                tokenize=True,
                add_generation_prompt=True,
                return_dict=True,
                return_tensors="pt"
            )

            inputs = inputs.to(self.device)

            with torch.inference_mode():

                generated_ids = self.model.generate(
                    **inputs,
                    max_new_tokens=1024,
                    do_sample=False,
                    use_cache=True
                )

            input_length = inputs["input_ids"].shape[1]

            generated_tokens = generated_ids[
                :, input_length:
            ]

            return self.processor.batch_decode(
                generated_tokens,
                skip_special_tokens=True,
                clean_up_tokenization_spaces=False
            )[0].strip()