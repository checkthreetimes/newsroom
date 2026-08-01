"""Featured-image generation providers."""

from app.services.images.base import ImageProvider, ImageResult
from app.services.images.placeholder import PlaceholderImageProvider
from app.services.images.stability import StabilityImageProvider


def build_image_provider(provider_name: str, media_dir, stability_api_key: str | None) -> ImageProvider:
    """Factory for the configured image provider.

    Falls back to the built-in placeholder provider when the requested
    provider is unavailable (e.g. missing API key) so image generation
    always works.
    """
    if provider_name == "stability" and stability_api_key:
        return StabilityImageProvider(api_key=stability_api_key, media_dir=media_dir)
    return PlaceholderImageProvider(media_dir=media_dir)


__all__ = [
    "ImageProvider",
    "ImageResult",
    "PlaceholderImageProvider",
    "StabilityImageProvider",
    "build_image_provider",
]
