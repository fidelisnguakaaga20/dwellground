import io

from PIL import Image


def picture(image_format="PNG", size=(16, 12), color="navy", **options):
    output = io.BytesIO()
    with Image.new("RGB", size, color) as image:
        image.save(output, format=image_format, **options)
    return output.getvalue()
