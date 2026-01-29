"""OpenAI Images API adapter (/v1/images/generations).

Supports DALL-E image generation with prompt, size, n, and response_format (b64_json or url).

Usage:
    gen = ImageGenerator(api_key="sk-...", api_host="https://api.openai.com")
    result = await gen.generate(
        prompt="A white cat",
        size="1024x1024",
        n=1,
        response_format="url"  # or "b64_json"
    )
    for img in result.images:
        print(img.url or img.b64_json[:50])
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Literal, Optional

import httpx
from pydantic import BaseModel, Field, ConfigDict

logger = logging.getLogger(__name__)


class ImageSize(str, Enum):
    """Supported image sizes for DALL-E."""
    SIZE_256 = "256x256"
    SIZE_512 = "512x512"
    SIZE_1024 = "1024x1024"
    SIZE_1792_1024 = "1792x1024"  # DALL-E 3
    SIZE_1024_1792 = "1024x1792"  # DALL-E 3


class ImageGenerateRequest(BaseModel):
    """Request parameters for image generation."""
    prompt: str = Field(..., description="Text description of the desired image")
    model: str = Field(default="dall-e-3", description="Model to use (dall-e-2 or dall-e-3)")
    n: int = Field(default=1, ge=1, le=10, description="Number of images to generate")
    size: str = Field(default="1024x1024", description="Image size")
    response_format: Literal["url", "b64_json"] = Field(
        default="url",
        description="Return format: url for temporary URL, b64_json for base64 data"
    )
    quality: Literal["standard", "hd"] = Field(
        default="standard",
        description="Image quality (DALL-E 3 only)"
    )
    style: Literal["vivid", "natural"] = Field(
        default="vivid",
        description="Image style (DALL-E 3 only)"
    )

    model_config = ConfigDict(extra="ignore")


@dataclass
class GeneratedImage:
    """A single generated image."""
    url: Optional[str] = None
    b64_json: Optional[str] = None
    revised_prompt: Optional[str] = None


@dataclass
class ImageGenerateResponse:
    """Response from image generation."""
    images: list[GeneratedImage] = field(default_factory=list)
    created: int = 0
    error: Optional[str] = None

    @property
    def success(self) -> bool:
        return self.error is None and len(self.images) > 0


class ImageGeneratorError(Exception):
    """Error during image generation."""
    def __init__(self, message: str, status_code: Optional[int] = None):
        self.message = message
        self.status_code = status_code
        super().__init__(message)


class ImageGenerator:
    """OpenAI Images API client.

    Wraps /v1/images/generations endpoint with error handling
    and unified response format.
    """

    DEFAULT_HOST = "https://api.openai.com"

    def __init__(
        self,
        api_key: str,
        api_host: Optional[str] = None,
        http_client_factory: Optional[Callable[[], httpx.AsyncClient]] = None,
    ):
        """Initialize image generator.

        Args:
            api_key: OpenAI API key
            api_host: API host (default: https://api.openai.com)
            http_client_factory: Optional factory for httpx client (for testing)
        """
        if not api_key:
            raise ValueError("API key is required")

        self._api_key = api_key
        self._api_host = (api_host or self.DEFAULT_HOST).rstrip("/")
        self._http_client_factory = http_client_factory or httpx.AsyncClient

    def _build_url(self) -> str:
        """Build the API endpoint URL."""
        base = self._api_host
        if not base.endswith("/v1"):
            base = f"{base}/v1"
        return f"{base}/images/generations"

    def _build_headers(self) -> dict[str, str]:
        """Build request headers (no key leakage in errors)."""
        return {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

    async def generate(
        self,
        prompt: str,
        *,
        model: str = "dall-e-3",
        n: int = 1,
        size: str = "1024x1024",
        response_format: Literal["url", "b64_json"] = "url",
        quality: Literal["standard", "hd"] = "standard",
        style: Literal["vivid", "natural"] = "vivid",
    ) -> ImageGenerateResponse:
        """Generate images from text prompt.

        Args:
            prompt: Text description of the desired image
            model: Model to use (dall-e-2 or dall-e-3)
            n: Number of images to generate (1-10)
            size: Image size (256x256, 512x512, 1024x1024, etc.)
            response_format: Return format (url or b64_json)
            quality: Image quality (standard or hd, DALL-E 3 only)
            style: Image style (vivid or natural, DALL-E 3 only)

        Returns:
            ImageGenerateResponse with generated images or error

        Raises:
            ImageGeneratorError: On API errors
        """
        request = ImageGenerateRequest(
            prompt=prompt,
            model=model,
            n=n,
            size=size,
            response_format=response_format,
            quality=quality,
            style=style,
        )

        payload = {
            "prompt": request.prompt,
            "model": request.model,
            "n": request.n,
            "size": request.size,
            "response_format": request.response_format,
        }

        # DALL-E 3 specific params
        if request.model == "dall-e-3":
            payload["quality"] = request.quality
            payload["style"] = request.style

        url = self._build_url()
        headers = self._build_headers()

        try:
            async with self._http_client_factory() as client:
                response = await client.post(
                    url,
                    json=payload,
                    headers=headers,
                    timeout=120.0,  # Image generation can be slow
                )

                if response.status_code != 200:
                    error_data = response.json() if response.content else {}
                    error_msg = error_data.get("error", {}).get("message", "Unknown error")
                    # Sanitize: don't include API key in error
                    logger.error(f"Image generation failed: {response.status_code}")
                    raise ImageGeneratorError(
                        f"API error: {error_msg}",
                        status_code=response.status_code
                    )

                data = response.json()

        except httpx.RequestError as e:
            logger.error(f"Request failed: {type(e).__name__}")
            raise ImageGeneratorError(f"Request failed: {type(e).__name__}")

        # Parse response
        images = []
        for item in data.get("data", []):
            images.append(GeneratedImage(
                url=item.get("url"),
                b64_json=item.get("b64_json"),
                revised_prompt=item.get("revised_prompt"),
            ))

        return ImageGenerateResponse(
            images=images,
            created=data.get("created", 0),
        )

    async def generate_from_request(self, request: ImageGenerateRequest) -> ImageGenerateResponse:
        """Generate images from a request object."""
        return await self.generate(
            prompt=request.prompt,
            model=request.model,
            n=request.n,
            size=request.size,
            response_format=request.response_format,
            quality=request.quality,
            style=request.style,
        )
