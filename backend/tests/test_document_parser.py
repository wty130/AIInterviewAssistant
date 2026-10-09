import struct
import unittest
import zipfile
from io import BytesIO

from app.modules.resume.doc_parser import OLE_SIGNATURE, extract_doc_text, extract_text_from_streams
from app.modules.resume.parser import clean_text, detect_document_type, validate_document_content

TEXT_START = 0x400


def build_word_streams(pieces: list[tuple[str, bool]], main_text_length: int, flags: int = 0x0200, nfib: int = 0x00C1):
    """Build a minimal WordDocument stream and table stream with the given (text, compressed) pieces."""
    word = bytearray(TEXT_START)
    struct.pack_into("<HH", word, 0, 0xA5EC, nfib)
    struct.pack_into("<H", word, 0x000A, flags)
    struct.pack_into("<i", word, 0x004C, main_text_length)

    cps = [0]
    fc_values = []
    for text, compressed in pieces:
        offset = len(word)
        if compressed:
            word += text.encode("cp1252")
            fc_values.append((offset * 2) | 0x40000000)
        else:
            word += text.encode("utf-16-le")
            fc_values.append(offset)
        cps.append(cps[-1] + len(text))

    plc = struct.pack(f"<{len(cps)}I", *cps)
    for fc in fc_values:
        plc += struct.pack("<HIH", 0, fc, 0)
    # A property block (Prc) precedes the piece table, as Word usually writes one.
    clx = b"\x01" + struct.pack("<h", 2) + b"\x00\x00" + b"\x02" + struct.pack("<I", len(plc)) + plc
    table = b"\x00" * 16 + clx
    struct.pack_into("<II", word, 0x01A2, 16, len(clx))
    return bytes(word), table


class DocParserTest(unittest.TestCase):
    def test_extracts_mixed_compressed_and_unicode_pieces(self):
        main = [
            ("Resume: ", True),
            ('张三\x13 HYPERLINK "https://example.com" \x14个人主页\x15\r', False),
            ("Skills\x07Python\x07\r", True),
        ]
        main_length = sum(len(text) for text, _ in main)
        word, table = build_word_streams(main + [("页眉内容\r", False)], main_length)

        text = extract_text_from_streams(word, table)

        self.assertEqual(text, "Resume: 张三个人主页\nSkills\tPython\t\n")
        self.assertNotIn("HYPERLINK", text)
        self.assertNotIn("页眉", text)

    def test_rejects_encrypted_and_old_documents(self):
        word, table = build_word_streams([("secret\r", True)], 7, flags=0x0200 | 0x0100)
        with self.assertRaisesRegex(ValueError, "加密"):
            extract_text_from_streams(word, table)

        word, table = build_word_streams([("old\r", True)], 4, nfib=0x0065)
        with self.assertRaisesRegex(ValueError, "Word 95"):
            extract_text_from_streams(word, table)

    def test_rejects_bytes_that_are_not_an_ole_file(self):
        with self.assertRaises(ValueError):
            extract_doc_text(b"definitely not a word file")


class DocumentTypeTest(unittest.TestCase):
    def test_detects_formats_from_content(self):
        docx = BytesIO()
        with zipfile.ZipFile(docx, "w") as archive:
            archive.writestr("word/document.xml", "<w:document/>")
        plain_zip = BytesIO()
        with zipfile.ZipFile(plain_zip, "w") as archive:
            archive.writestr("readme.txt", "hi")

        self.assertEqual(detect_document_type(b"%PDF-1.7\n..."), "pdf")
        self.assertEqual(detect_document_type(OLE_SIGNATURE + b"\x00" * 64), "doc")
        self.assertEqual(detect_document_type(docx.getvalue()), "docx")
        self.assertIsNone(detect_document_type(plain_zip.getvalue()))
        self.assertEqual(detect_document_type("简历内容".encode("utf-8")), "text")
        self.assertEqual(detect_document_type("简历内容".encode("gbk")), "text")
        self.assertIsNone(detect_document_type(b"MZ\x90\x00\x03\x00\x00\x00"))

    def test_validate_rejects_mismatched_extension(self):
        validate_document_content(b"%PDF-1.4 body", ".pdf")
        validate_document_content("# 标题".encode("utf-8"), ".md")
        with self.assertRaisesRegex(ValueError, "DOCX"):
            validate_document_content(b"%PDF-1.4 body", ".docx")
        with self.assertRaisesRegex(ValueError, "不支持"):
            validate_document_content(b"data", ".exe")

    def test_clean_text_normalizes_whitespace_and_control_characters(self):
        raw = "姓名：张三　\r\n\r\n\r\n\r\n技能：Python   \x0c\r\n\x00工作经历"

        self.assertEqual(clean_text(raw), "姓名：张三\n\n技能：Python\n工作经历")


if __name__ == "__main__":
    unittest.main()
