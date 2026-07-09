import re

file_path = r'd:\xm\backend\app\modules\knowledge\rag_pipeline.py'
with open(file_path, 'r', encoding='utf-8') as f:
    content = f.read()

# 1. Add _parse_heading method to DocumentProcessor
parse_heading_code = '''
    def _parse_heading(self, text: str) -> tuple[bool, int, str]:
        """
        判断一段文本的开头是否是标题（Markdown 或 Q&A），
        返回 (是否标题, 层级, 标题纯文本)
        """
        first_line = text.strip().split("\\n")[0].strip()
        if not first_line:
            return False, 0, ""

        # 1. Markdown 标题
        m = _HEADING_PATTERN.match(first_line)
        if m:
            return True, len(m.group(1)), m.group(2).strip()

        # 2. Q&A 题目标题
        if len(first_line) <= 120:
            # 必须以数字或"第X题"开头
            if re.match(r"^(?:\\d+[.)、]|第[一二三四五六七八九十百千万0-9]+[题、.])\\s*.+", first_line):
                # 必须包含疑问词或问号
                if re.search(r"[？?]|是什么|为什么|如何|怎么|区别|原理|机制|场景|作用|问题|优缺点", first_line):
                    return True, 2, first_line  # 当作二级标题

        return False, 0, ""
'''

if '_parse_heading' not in content:
    idx = content.find('def _protect_special_blocks')
    content = content[:idx] + parse_heading_code.strip() + '\n\n    ' + content[idx:]

# 2. Modify _merge_splits to break on headings
old_merge = '''
        for part in parts:
            part = part.strip()
            if not part:
                continue

            if len(part) > self.chunk_size:
'''
new_merge = '''
        for part in parts:
            part = part.strip()
            if not part:
                continue

            # 如果 part 是一段新的标题/题目，且当前已经积累了内容，强制换块
            # 这样标题就不会被合并到上一个 chunk 的尾部
            is_heading, _, _ = self._parse_heading(part)
            if is_heading and current_parts:
                merged = sep.join(current_parts).strip()
                if merged:
                    chunks.append(merged)
                current_parts = []
                current_len = 0

            if len(part) > self.chunk_size:
'''
content = content.replace(old_merge, new_merge)

# 3. Modify _build_heading_index to use the new logic
old_build_heading = '''
    def _build_heading_index(self, text: str) -> list[tuple[int, int, str]]:
        """
        扫描文本，返回所有 Markdown 标题的位置信息。

        Returns:
            [(char_pos, heading_level, heading_text), ...] 按位置升序
        """
        index: list[tuple[int, int, str]] = []
        for match in _HEADING_PATTERN.finditer(text):
            level = len(match.group(1))
            title = match.group(2).strip()
            index.append((match.start(), level, title))
        return index
'''
new_build_heading = '''
    def _build_heading_index(self, text: str) -> list[tuple[int, int, str]]:
        """
        扫描文本，返回所有标题（含 Q&A）的位置信息。
        """
        index: list[tuple[int, int, str]] = []
        lines = text.split("\\n")
        current_pos = 0
        for line in lines:
            if line.strip():
                is_h, level, title = self._parse_heading(line)
                if is_h:
                    # 找到该行在原文本中的实际位置（容错）
                    real_pos = text.find(line.strip(), current_pos)
                    if real_pos != -1:
                        index.append((real_pos, level, title))
            current_pos += len(line) + 1
        return index
'''
content = content.replace(old_build_heading.strip(), new_build_heading.strip())

with open(file_path, 'w', encoding='utf-8') as f:
    f.write(content)

print("rag_pipeline.py patched successfully.")
