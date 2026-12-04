from io import BytesIO
import warnings

from PIL import Image, ImageOps, UnidentifiedImageError


MAX_IMAGE_PIXELS = 20_000_000
IMAGE_FORMATS = {
    "JPEG": ("jpg", "JPEG", "RGB"),
    "PNG": ("png", "PNG", None),
    "WEBP": ("webp", "WEBP", None),
}


class InvalidImageError(ValueError):
    pass


class ImageTooLargeError(ValueError):
    pass


def normalize_image_upload(stream, max_bytes):
    content = stream.read(max_bytes + 1)
    if len(content) > max_bytes:
        raise ImageTooLargeError("Photographs must be no larger than 5 MB.")
    if not content:
        raise InvalidImageError("The uploaded file is empty.")

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(content)) as image:
                image_format = image.format
                if image_format not in IMAGE_FORMATS:
                    raise InvalidImageError(
                        "Choose a JPEG, PNG or WebP photograph."
                    )
                if image.width * image.height > MAX_IMAGE_PIXELS:
                    raise InvalidImageError(
                        "The photograph dimensions are too large."
                    )
                has_alpha = (
                    "A" in image.getbands() or "transparency" in image.info
                )
                image.verify()

            with Image.open(BytesIO(content)) as image:
                image = ImageOps.exif_transpose(image)
                extension, output_format, required_mode = IMAGE_FORMATS[image_format]
                if required_mode:
                    image = image.convert(required_mode)
                elif has_alpha:
                    image = image.convert("RGBA")
                else:
                    image = image.convert("RGB")

                output = BytesIO()
                save_options = {"optimize": True}
                if output_format == "WEBP":
                    save_options.update(quality=85, method=6)
                image.save(output, format=output_format, **save_options)
                return output.getvalue(), extension
    except InvalidImageError:
        raise
    except (
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
        OSError,
        SyntaxError,
        UnidentifiedImageError,
        ValueError,
    ) as error:
        raise InvalidImageError(
            "The uploaded file is not a valid JPEG, PNG or WebP photograph."
        ) from error
