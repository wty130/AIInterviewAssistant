"""Text extraction for legacy Word 97-2003 (.doc) files.

Follows the [MS-DOC] binary format, the same approach Apache POI uses: the File Information
Block (FIB) in the WordDocument stream locates the piece table (CLX) in the table stream, and
each piece points at a run of main-document text stored either as cp1252 bytes ("compressed")
or as UTF-16LE.
"""

import struct
from io import BytesIO

import olefile

OLE_SIGNATURE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"

_FIB_IDENT = 0xA5EC
_FIB_FLAGS_OFFSET = 0x000A
_FIB_CCP_TEXT_OFFSET = 0x004C  # FibRgLw97.ccpText: length of the main document in characters
_FIB_FC_CLX_OFFSET = 0x01A2  # FibRgFcLcb97.fcClx / lcbClx
_FLAG_ENCRYPTED = 0x0100
_FLAG_WHICH_TABLE_STREAM = 0x0200
_MIN_WORD97_NFIB = 0x00C1

_CLX_PRC = 0x01
_CLX_PCDT = 0x02
_PCD_SIZE = 8
_FC_COMPRESSED_FLAG = 0x40000000
_FC_MASK = 0x3FFFFFFF

_FIELD_BEGIN = "\x13"
_FIELD_SEPARATOR = "\x14"
_FIELD_END = "\x15"
_CHAR_REPLACEMENTS = {
    "\r": "\n",  # paragraph mark
    "\x0b": "\n",  # line break
    "\x0c": "\n",  # page / section break
    "\x07": "\t",  # table cell / row mark
    "\x1e": "-",  # non-breaking hyphen
    "\xa0": " ",  # non-breaking space
}
# Placeholders for pictures, footnote references, drawn objects and optional hyphens carry no text.
_DROPPED_CHARS = {"\x01", "\x02", "\x05", "\x08", "\x1f"}


def extract_doc_text(data: bytes) -> str:
    try:
        ole = olefile.OleFileIO(BytesIO(data))
    except OSError as exc:
        raise ValueError("不是有效的 .doc 文件") from exc

    with ole:
        if not ole.exists("WordDocument"):
            raise ValueError("不是 Word 文档（缺少 WordDocument 数据）")
        word_stream = ole.openstream("WordDocument").read()

        flags = _check_fib(word_stream)
        table_name = "1Table" if flags & _FLAG_WHICH_TABLE_STREAM else "0Table"
        if not ole.exists(table_name):
            raise ValueError("Word 文档结构不完整（缺少表格流）")
        table_stream = ole.openstream(table_name).read()

    return extract_text_from_streams(word_stream, table_stream)


def extract_text_from_streams(word_stream: bytes, table_stream: bytes) -> str:
    """Extract main-document text given the WordDocument stream and its table stream."""
    _check_fib(word_stream)
    main_text_length = struct.unpack_from("<i", word_stream, _FIB_CCP_TEXT_OFFSET)[0]
    fc_clx, lcb_clx = struct.unpack_from("<II", word_stream, _FIB_FC_CLX_OFFSET)
    pieces = _read_piece_table(table_stream[fc_clx:fc_clx + lcb_clx])
    raw_text = _read_pieces(word_stream, pieces, main_text_length)
    return _clean_word_text(raw_text)


def _check_fib(word_stream: bytes) -> int:
    """Validate the File Information Block and return its flags."""
    if len(word_stream) < _FIB_FC_CLX_OFFSET + 8:
        raise ValueError("Word 文档结构不完整")
    ident, nfib = struct.unpack_from("<HH", word_stream, 0)
    if ident != _FIB_IDENT:
        raise ValueError("不是 Word 文档（文件标识不匹配）")
    if nfib < _MIN_WORD97_NFIB:
        raise ValueError("不支持 Word 95 及更早版本的 .doc，请另存为 DOCX 后上传")
    flags = struct.unpack_from("<H", word_stream, _FIB_FLAGS_OFFSET)[0]
    if flags & _FLAG_ENCRYPTED:
        raise ValueError("文档已加密，请取消密码后再上传")
    return flags


def _read_piece_table(clx: bytes) -> list[tuple[int, int, int, bool]]:
    """Return (cp_start, cp_end, file_offset, compressed) for every text piece."""
    position = 0
    # Skip any Prc blocks (property modifiers) that precede the piece table.
    while position < len(clx) and clx[position] == _CLX_PRC:
        grpprl_size = struct.unpack_from("<h", clx, position + 1)[0]
        position += 3 + grpprl_size

    if position >= len(clx) or clx[position] != _CLX_PCDT:
        raise ValueError("无法读取 Word 文档的正文结构")
    plc_size = struct.unpack_from("<I", clx, position + 1)[0]
    plc = clx[position + 5:position + 5 + plc_size]

    piece_count = (len(plc) - 4) // (4 + _PCD_SIZE)
    if piece_count <= 0:
        return []
    cps = struct.unpack_from(f"<{piece_count + 1}I", plc, 0)
    pcd_start = 4 * (piece_count + 1)

    pieces = []
    for index in range(piece_count):
        fc_value = struct.unpack_from("<I", plc, pcd_start + index * _PCD_SIZE + 2)[0]
        compressed = bool(fc_value & _FC_COMPRESSED_FLAG)
        offset = fc_value & _FC_MASK
        if compressed:
            offset //= 2
        pieces.append((cps[index], cps[index + 1], offset, compressed))
    return pieces


def _read_pieces(word_stream: bytes, pieces: list[tuple[int, int, int, bool]], main_text_length: int) -> str:
    parts = []
    for cp_start, cp_end, offset, compressed in pieces:
        # Only the main document; headers, footnotes and comments follow it in the CP space.
        cp_end = min(cp_end, main_text_length) if main_text_length > 0 else cp_end
        if cp_end <= cp_start:
            continue
        char_count = cp_end - cp_start
        if compressed:
            parts.append(word_stream[offset:offset + char_count].decode("cp1252", errors="replace"))
        else:
            parts.append(word_stream[offset:offset + 2 * char_count].decode("utf-16-le", errors="replace"))
    return "".join(parts)


def _clean_word_text(text: str) -> str:
    output = []
    # Field codes (e.g. HYPERLINK "...") sit between begin and separator; keep only the displayed result.
    field_depth_in_code: list[bool] = []
    for char in text:
        if char == _FIELD_BEGIN:
            field_depth_in_code.append(True)
            continue
        if char == _FIELD_SEPARATOR:
            if field_depth_in_code:
                field_depth_in_code[-1] = False
            continue
        if char == _FIELD_END:
            if field_depth_in_code:
                field_depth_in_code.pop()
            continue
        if any(field_depth_in_code):
            continue
        if char in _DROPPED_CHARS:
            continue
        output.append(_CHAR_REPLACEMENTS.get(char, char))
    return "".join(output)
