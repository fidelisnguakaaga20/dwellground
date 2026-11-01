import io

from pypdf import PdfWriter


def pdf(pages=1, encrypted=False):
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=200, height=200)
    if encrypted:
        writer.encrypt("Synthetic fixture passphrase")
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()
