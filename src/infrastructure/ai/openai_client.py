import os
import json
import base64
import time

from io import BytesIO
from typing import Any

from PIL import Image
from dotenv import load_dotenv
from openai import AsyncOpenAI
from langsmith import traceable, get_current_run_tree

load_dotenv()


class OpenAIClient:

    def __init__(self, model: str | None = None):

        self.model = model or os.getenv(
            "OPENAI_MODEL",
            "gpt-4.1-mini"
        )

        self.client = AsyncOpenAI(
            api_key=os.environ["OPENAI_API_KEY"],
            timeout=90.0,
            max_retries=2
        )

    def encode_image(self, image: Image.Image) -> str:

        buffer = BytesIO()

        image.convert("RGB").save(
            buffer,
            format="PNG"
        )

        encoded = base64.b64encode(
            buffer.getvalue()
        ).decode("utf-8")

        return f"data:image/png;base64,{encoded}"

    @traceable(
        name="OpenAI - Multimodal Analysis",
        run_type="llm",
        process_inputs=lambda inputs: {
            "content": "[REDACTED]"
        },
        process_outputs=lambda outputs: {
            "content": "[REDACTED]"
        }
    )
    async def analyze_document(
        self,
        image: Image.Image,
        system_prompt: str,
        user_prompt: str
    ) -> dict[str, Any]:

        run = get_current_run_tree()

        started = time.perf_counter()

        if run:
            run.add_metadata({
                "ls_provider": "openai",
                "ls_model_name": self.model,
                "ls_model_type": "chat",
                "image_width": image.width,
                "image_height": image.height,
                "system_prompt_characters": len(system_prompt),
                "user_prompt_characters": len(user_prompt)
            })

        response = await self.client.chat.completions.create(
            model=self.model,
            messages=[
                {
                    "role": "system",
                    "content": system_prompt
                },
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": user_prompt
                        },
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": self.encode_image(image)
                            }
                        }
                    ]
                }
            ],
            response_format={
                "type": "json_object"
            }
        )

        elapsed = time.perf_counter() - started

        if run:

            metadata = {
                "response_model": response.model,
                "response_id": response.id,
                "finish_reason": response.choices[0].finish_reason,
                "request_seconds": round(elapsed, 3)
            }

            if response.usage:

                usage = response.usage

                metadata.update({
                    "input_tokens": usage.prompt_tokens,
                    "output_tokens": usage.completion_tokens,
                    "total_tokens": usage.total_tokens
                })

                run.add_outputs({
                    "usage_metadata": {
                        "input_tokens": usage.prompt_tokens,
                        "output_tokens": usage.completion_tokens,
                        "total_tokens": usage.total_tokens
                    }
                })

            run.add_metadata(metadata)

        content = response.choices[0].message.content

        if not content:
            raise ValueError(
                "OpenAI returned an empty response."
            )

        result = json.loads(content)

        if not isinstance(result, dict):
            raise ValueError(
                "OpenAI response must be a JSON object."
            )

        if run:

            metadata = {
                "response_characters": len(content),
                "json_valid": True,
                "response_fields": len(result)
            }

            issues = result.get("issues")

            if isinstance(issues, list):

                metadata.update({
                    "validation_issues": len(issues),
                    "validation_errors": sum(
                        isinstance(issue, dict)
                        and issue.get("severity") == "error"
                        for issue in issues
                    ),
                    "validation_warnings": sum(
                        isinstance(issue, dict)
                        and issue.get("severity") == "warning"
                        for issue in issues
                    )
                })

            run.add_metadata(metadata)

        return result
