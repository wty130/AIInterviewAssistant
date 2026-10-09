"""Document text extraction shared by resumes and knowledge bases."""

import re
import zipfile
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
from io import BytesIO
from pathlib import Path

from docx import Document
from pypdf import PdfReader

from app.modules.resume.doc_parser import OLE_SIGNATURE, extract_doc_text

PARSE_TIMEOUT_SECONDS = 60
# Parsing runs in worker threads so a pathological file cannot hold a request forever.
_parse_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="document-parse")

_EXPECTED_TYPES = {
    ".pdf": "pdf",
    ".docx": "docx",
    ".doc": "doc",
    ".txt": "text",
    ".md": "text",
    ".markdown": "text",
}
_TYPE_LABELS = {"pdf": "PDF", "docx": "DOCX", "doc": "DOC", "text": "文本"}
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def detect_document_type(content: bytes) -> str | None:
    """Identify the real format from the file content, independent of the extension."""
    head = content[:1024]
    if b"%PDF-" in head:
        return "pdf"
    if content.startswith(OLE_SIGNATURE):
        return "doc"
    if content.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(BytesIO(content)) as archive:
                if "word/document.xml" in archive.namelist():
                    return "docx"
        except zipfile.BadZipFile:
            return None
        return None
    if b"\x00" not in content[:4096] and _decode_text(content) is not None:
        return "text"
    return None


def validate_document_content(content: bytes, extension: str) -> None:
    """Reject files whose content does not match their extension (e.g. a renamed executable)."""
    expected = _EXPECTED_TYPES.get(extension.lower())
    if expected is None:
        raise ValueError(f"不支持的文件类型：{extension}")
    actual = detect_document_type(content)
    if actual != expected:
        raise ValueError(f"文件内容与扩展名不符：这不是一个有效的 {_TYPE_LABELS[expected]} 文件")


def parse_resume_file(file_path: str, extension: str, timeout: float = PARSE_TIMEOUT_SECONDS) -> str:
    """
    Parse a resume file and extract its text content.
    Returns the cleaned text. Raises an exception if parsing fails or times out.
    """
    if not Path(file_path).exists():
        raise FileNotFoundError(f"File not found: {file_path}")

    future = _parse_executor.submit(_parse_by_extension, file_path, extension.lower())
    try:
        text = future.result(timeout=timeout)
    except FutureTimeoutError as exc:
        raise ValueError("文件解析超时，请检查文件内容是否异常") from exc
    return clean_text(text)


def clean_text(text: str) -> str:
    """Normalize extracted text: line endings, control characters, trailing spaces, blank runs."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("　", " ")
    text = _CONTROL_CHARS.sub("", text)
    lines = [line.rstrip() for line in text.split("\n")]
    text = "\n".join(lines)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _parse_by_extension(file_path: str, ext: str) -> str:
    if ext == ".pdf":
        return _parse_pdf(file_path)
    if ext == ".docx":
        return _parse_docx(file_path)
    if ext == ".doc":
        return extract_doc_text(Path(file_path).read_bytes())
    if ext == ".txt":
        return _parse_txt(file_path)
    raise ValueError(f"Unsupported file extension for parsing: {ext}")


# PDF and DOCX are parsed from memory: the libraries can leave the file open when parsing fails,
# which on Windows blocks deleting it afterwards.
def _parse_pdf(file_path: str) -> str:
    reader = PdfReader(BytesIO(Path(file_path).read_bytes()))
    text_blocks = []
    for page in reader.pages:
        text = page.extract_text()
        if text:
            text_blocks.append(text)
    return "\n".join(text_blocks)


def _parse_docx(file_path: str) -> str:
    doc = Document(BytesIO(Path(file_path).read_bytes()))
    text_blocks = [paragraph.text for paragraph in doc.paragraphs if paragraph.text.strip()]
    return "\n".join(text_blocks)


def _parse_txt(file_path: str) -> str:
    content = Path(file_path).read_bytes()
    return _decode_text(content) or content.decode("utf-8", errors="ignore")


def _decode_text(content: bytes) -> str | None:
    # Chinese text saved by Windows tools is often GBK; gb18030 is its superset.
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    return None
