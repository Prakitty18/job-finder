import re
from pathlib import Path


class ResumeError(Exception):
    pass


def read_resume(path: Path) -> str:
    if not path.exists():
        raise ResumeError(f"resume not found: {path}")
    if path.suffix.lower() == ".pdf":
        import pypdfium2

        try:
            with pypdfium2.PdfDocument(str(path)) as document:
                text = "\n".join(page.get_textpage().get_text_bounded() for page in document)
        except pypdfium2.PdfiumError as error:
            raise ResumeError(f"could not read {path.name}: {error}") from error
    elif path.suffix.lower() in (".txt", ".md"):
        text = path.read_text(encoding="utf-8")
    else:
        raise ResumeError("the resume must be a .pdf, .txt or .md file")
    if len(text.strip()) < 200:
        raise ResumeError(f"{path.name} has almost no readable text; is it a scanned image?")
    return text


def redact_contacts(text: str) -> str:
    """Drop email addresses, links and phone numbers; scoring never needs them."""
    text = re.sub(r"\S+@\S+\.\S+", "[email]", text)
    text = re.sub(r"(?:https?://|www\.)\S+", "[link]", text)
    return re.sub(r"\+?\(?\d(?:[\s().-]?\d){9,13}(?!\d)", "[phone]", text)
