import traceback
from pathlib import Path

from pypdf import PdfReader
from docx import Document


def parse_resume_file(file_path: str, extension: str) -> str:
    """
    Parse a resume file and extract its text content.
    Returns the extracted text. Raises an exception if parsing fails.
    """
    if not Path(file_path).exists():
        raise FileNotFoundError(f"File not found: {file_path}")

    ext = extension.lower()

    if ext == ".pdf":
        return _parse_pdf(file_path)
    elif ext == ".docx":
        return _parse_docx(file_path)
    elif ext == ".txt":
        return _parse_txt(file_path)
    elif ext == ".doc":
        raise ValueError("The .doc format is currently not supported for parsing. Please convert to .docx or .pdf.")
    else:
        raise ValueError(f"Unsupported file extension for parsing: {ext}")


def _parse_pdf(file_path: str) -> str:
    reader = PdfReader(file_path)
    text_blocks = []
    for page in reader.pages:
        text = page.extract_text()
        if text:
            text_blocks.append(text)
    return "\n".join(text_blocks)


def _parse_docx(file_path: str) -> str:
    doc = Document(file_path)
    text_blocks = [paragraph.text for paragraph in doc.paragraphs if paragraph.text.strip()]
    return "\n".join(text_blocks)


def _parse_txt(file_path: str) -> str:
    with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
        return f.read()
