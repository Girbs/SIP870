import os
import logging
import threading
import time

from pathlib import Path

import torch
from PIL import Image

from transformers import (
    AutoProcessor,
    Qwen2_5_VLForConditionalGeneration
)

from dotenv import load_dotenv
from langsmith import traceable, get_current_run_tree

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

    @traceable(
        name="Qwen - Model Loading",
        run_type="chain",
        process_inputs=lambda inputs: {},
        process_outputs=lambda outputs: {}
    )
    def load(self) -> None:

        run = get_current_run_tree()

        if self.model is not None:

            if run:
                run.add_metadata({
                    "cached": True,
                    "device": self.device
                })

            return

        started = time.perf_counter()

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

        if run:
            run.add_metadata({
                "model_name": self.model_path.name,
                "device": self.device,
                "precision": "bfloat16",
                "cached": False,
                "loading_seconds": round(
                    time.perf_counter() - started, 3
                ),
                "parameters": sum(
                    p.numel() for p in model.parameters()
                )
            })

        logger.info("Invoice model loaded successfully")

    @traceable(
        name="Qwen - Tokenization",
        run_type="chain",
        process_inputs=lambda inputs: {},
        process_outputs=lambda outputs: {}
    )
    def prepare_inputs(self, image):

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

        return inputs.to(self.device)

    @traceable(
        name="Qwen - Model Inference",
        run_type="llm",
        process_inputs=lambda inputs: {
            "content": "[REDACTED]"
        },
        process_outputs=lambda outputs: {
            "content": "[REDACTED]"
        }
    )
    def generate(self, inputs):

        run = get_current_run_tree()

        input_length = inputs["input_ids"].shape[1]

        started = time.perf_counter()

        if run:
            run.add_metadata({
                "ls_provider": "local",
                "ls_model_name": self.model_path.name,
                "ls_model_type": "chat",
                "device": self.device,
                "precision": "bfloat16",
                "max_new_tokens": 4096,
                "temperature": 0,
                "input_tokens": input_length
            })

        with torch.inference_mode():

            generated_ids = self.model.generate(
                **inputs,
                max_new_tokens=4096,
                do_sample=False,
                use_cache=True
            )

        generated_tokens = generated_ids[
            :, input_length:
        ]

        output_length = generated_tokens.shape[1]

        elapsed = time.perf_counter() - started

        if run:

            run.add_metadata({
                "output_tokens": output_length,
                "total_tokens": input_length + output_length,
                "inference_seconds": round(elapsed, 3),
                "tokens_per_second": round(
                    output_length / max(elapsed, 0.001), 2
                ),
                "generation_limit_reached": output_length >= 4096
            })

            run.add_outputs({
                "usage_metadata": {
                    "input_tokens": input_length,
                    "output_tokens": output_length,
                    "total_tokens": input_length + output_length
                }
            })

        return generated_tokens

    @traceable(
        name="Qwen - Response Decoding",
        run_type="chain",
        process_inputs=lambda inputs: {},
        process_outputs=lambda outputs: {
            "content": "[REDACTED]"
        }
    )
    def decode(self, generated_tokens):

        return self.processor.batch_decode(
            generated_tokens,
            skip_special_tokens=True,
            clean_up_tokenization_spaces=False
        )[0].strip()

    @traceable(
        name="Qwen - Invoice Extraction",
        run_type="chain",
        process_inputs=lambda inputs: {
            "document": "[REDACTED]"
        },
        process_outputs=lambda outputs: {
            "content": "[REDACTED]"
        }
    )
    def extract(self, image: Image.Image) -> str:

        run = get_current_run_tree()

        started = time.perf_counter()

        with self._lock:

            lock_wait = time.perf_counter() - started

            if run:
                run.add_metadata({
                    "agent": "extraction_agent",
                    "model_name": self.model_path.name,
                    "base_model": "Qwen2.5-VL-3B-Instruct",
                    "hosting": "local",
                    "device": self.device,
                    "image_width": image.width,
                    "image_height": image.height,
                    "lock_wait_seconds": round(lock_wait, 3)
                })

            self.load()

            inputs = self.prepare_inputs(image)

            generated_tokens = self.generate(inputs)

            result = self.decode(generated_tokens)

            if run:
                run.add_metadata({
                    "response_characters": len(result),
                    "extraction_seconds": round(
                        time.perf_counter() - started, 3
                    )
                })

            return result
