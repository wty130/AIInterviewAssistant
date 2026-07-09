"""
RAG 数据清洗与检索重排流水线
=====================================

设计原则：
  • 纯 Python 实现，不依赖 LangChain / LlamaIndex 等大型 RAG 框架
  • 面向对象封装，与项目现有 FastAPI 结构无缝集成
  • 两个核心组件：
      1. DocumentProcessor  —— 递归切分 + 动态上下文前置 (Context Prepending)
      2. TwoStageRetriever  —— 粗排(向量/关键词) + 精排(Reranker)

用法示例：
    processor = DocumentProcessor()
    chunks = processor.process(text, source="redis_guide.md")

    retriever = TwoStageRetriever(reranker=BgeReranker())
    results = retriever.retrieve_and_rerank(query, chunks)
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable


# ---------------------------------------------------------------------------
# 数据结构
# ---------------------------------------------------------------------------

@dataclass
class ChunkRecord:
    """
    一个切片的完整信息记录。

    Attributes:
        raw_text:       原始切片文本（纯内容，不含前缀标签）
        embedding_text: 用于调用 Embedding 模型的最终文本
                        格式：[上下文：父级链] \n\n 原始切片文本
        metadata:       附加元信息（来源文件名、父级上下文链）
    """
    raw_text: str
    embedding_text: str
    metadata: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        """转换为字典，与原有 service.py 的返回约定兼容。"""
        return {
            "raw_text": self.raw_text,
            "embedding_text": self.embedding_text,
            "metadata": self.metadata,
        }


# ---------------------------------------------------------------------------
# ① DocumentProcessor：递归切分 + 动态上下文前置
# ---------------------------------------------------------------------------

# 停顿符优先级（从粗到细）
_SEPARATORS = ["\n\n", "\n", "。", " ", ""]

# 匹配 Markdown 标题（# / ## / ### …），最多 6 级
_HEADING_PATTERN = re.compile(r"^(#{1,6})\s+(.+)$", re.MULTILINE)

# 代码块边界标记
_CODE_FENCE_PATTERN = re.compile(r"^```")

# 表格行（以 | 开头的行）
_TABLE_ROW_PATTERN = re.compile(r"^\|.+\|", re.MULTILINE)

_QUESTION_HEADING_TERMS = (
    "什么",
    "是什么",
    "为什么",
    "如何",
    "怎么",
    "怎么办",
    "怎样",
    "是否",
    "哪些",
    "哪几",
    "有什么",
    "有哪些",
    "区别",
    "对比",
    "含义",
    "原理",
    "机制",
    "流程",
    "步骤",
    "作用",
    "优势",
    "缺点",
    "特点",
    "优缺点",
)

_QUESTION_PREFIX_PATTERN = re.compile(r"^(?:Q|q|问|问题)\s*[:：]\s*(.+)$")
_ANSWER_PREFIX_PATTERN = re.compile(r"^(?:A|a|答|答案)\s*[:：]\s*(.*)$")
_NUMBERED_QUESTION_PATTERN = re.compile(
    r"^(?:(?:\d+)|(?:第\s*[一二三四五六七八九十百千万0-9]+\s*题))\s*[.)、:：\s]+\s*(.+)$"
)


class DocumentProcessor:
    """
    通用文档处理器：递归切分 + 动态上下文前置。

    核心特性：
      1. 递归递进切分 —— 优先在段落边界（\n\n）切断，
         其次在行边界（\n），最后才按字符，绝不硬截断语义单元。
      2. 代码块 / 表格保护 —— 检测到 ``` 块或连续表格行时，
         尽量将整体作为一个 Chunk，避免从中间断开。
      3. 动态上下文继承 —— 追踪每个切片上方最近的标题链，
         将其作为前缀拼接到 embedding_text，彻底解决碎片化语义问题。
    """

    def __init__(self, chunk_size: int = 600, chunk_overlap: int = 60):
        """
        Args:
            chunk_size:    单个 Chunk 的目标字符数上限（默认 600）
            chunk_overlap: 相邻 Chunk 之间的重叠字符数（默认 60），
                           用于保持上下文连续性，防止关键信息被切断在边界处
        """
        if chunk_size <= 0:
            raise ValueError("chunk_size 必须大于 0")
        if chunk_overlap < 0:
            raise ValueError("chunk_overlap 不能为负数")
        if chunk_overlap >= chunk_size:
            raise ValueError("chunk_overlap 必须小于 chunk_size")

        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap

    # ------------------------------------------------------------------
    # 公开接口
    # ------------------------------------------------------------------

    def process(self, text: str, source: str = "") -> list[dict]:
        """
        对给定文本执行完整的切分 + 上下文前置流水线。

        Args:
            text:   待处理的原始文档文本
            source: 文件来源标识（如文件名），写入 metadata.source

        Returns:
            List[dict]，每个元素结构：
            {
                "raw_text":       str,   # 原始切片文本
                "embedding_text": str,   # [上下文：...] \n\n 原始切片文本
                "metadata": {
                    "source":         str,  # 文件名
                    "parent_context": str,  # 父级标题链，如 "第一章 -> 1.2 节"
                }
            }
        """
        if not text or not text.strip():
            return []

        qa_records = self._build_qa_records(text, source)
        if qa_records and self._should_use_qa_records(text, qa_records):
            return [record.to_dict() for record in qa_records]

        # Step 1：预处理 —— 保护代码块和表格，统一换行符
        protected_text, protected_blocks = self._protect_special_blocks(text)

        # Step 2：递归切分
        raw_chunks = self._recursive_split(protected_text, _SEPARATORS)

        # Step 3：还原被保护的块
        raw_chunks = [self._restore_special_blocks(chunk, protected_blocks) for chunk in raw_chunks]

        # Step 4：动态追踪标题上下文，拼接 embedding_text
        records = self._build_records_with_context(raw_chunks, text, source)

        return [record.to_dict() for record in records]

    # ------------------------------------------------------------------
    # Step 1：代码块 / 表格保护
    # ------------------------------------------------------------------

    def _parse_heading(self, text: str) -> tuple[bool, int, str]:
        """
        判断一段文本的开头是否是标题（Markdown 或 Q&A），
        返回 (是否标题, 层级, 标题纯文本)
        """
        first_line = text.strip().split("\n")[0].strip()
        if not first_line:
            return False, 0, ""
        if self._is_structural_non_question_line(first_line):
            return False, 0, ""

        # 1. Markdown 标题
        m = _HEADING_PATTERN.match(first_line)
        if m:
            return True, len(m.group(1)), m.group(2).strip()

        # 2. Q&A 题目标题
        if len(first_line) <= 120:
            if self._extract_question_text(first_line):
                return True, 2, first_line  # 当作二级标题

        return False, 0, ""

    def _build_qa_records(self, text: str, source: str) -> list[ChunkRecord]:
        records: list[ChunkRecord] = []
        current_question = ""
        current_answer_lines: list[str] = []
        current_title_path: list[str] = []
        heading_stack: dict[int, str] = {}

        def flush_current() -> None:
            nonlocal current_question, current_answer_lines, current_title_path
            if not current_question:
                return
            answer = self._format_answer_lines(current_answer_lines)
            if not answer:
                current_question = ""
                current_answer_lines = []
                current_title_path = []
                return

            parent_context = " -> ".join(current_title_path)
            raw_text = f"【问题】{current_question}\n【答案】{answer}"
            if parent_context:
                embedding_text = f"分类：{parent_context}\n问题：{current_question}"
                llm_context = f"【分类】{parent_context}\n{raw_text}"
            else:
                embedding_text = f"问题：{current_question}"
                llm_context = raw_text

            records.append(
                ChunkRecord(
                    raw_text=llm_context,
                    embedding_text=embedding_text,
                    metadata={
                        "source": source,
                        "parent_context": parent_context,
                        "chunkType": "qa",
                        "question": current_question,
                        "answer": answer,
                        "titlePath": current_title_path,
                        "chunkSchemaVersion": "qa_v1",
                        "splitter": "qa_chunker_v1",
                        "embeddingText": embedding_text,
                        "llmContext": llm_context,
                    },
                )
            )
            current_question = ""
            current_answer_lines = []
            current_title_path = []

        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line:
                if current_question and current_answer_lines:
                    current_answer_lines.append("")
                continue

            markdown_heading = _HEADING_PATTERN.match(line)
            if markdown_heading:
                level = len(markdown_heading.group(1))
                title = markdown_heading.group(2).strip()
                question = self._extract_question_text(title)
                if question:
                    flush_current()
                    current_question = question
                    current_answer_lines = []
                    current_title_path = self._title_path_from_stack(heading_stack)
                    continue

                flush_current()
                for deeper_level in range(level, 7):
                    heading_stack.pop(deeper_level, None)
                heading_stack[level] = title
                continue

            question = self._extract_question_text(line)
            if question:
                flush_current()
                current_question = question
                current_answer_lines = []
                current_title_path = self._title_path_from_stack(heading_stack)
                continue

            if current_question:
                current_answer_lines.append(self._strip_answer_prefix(line))

        flush_current()
        return records

    def _title_path_from_stack(self, heading_stack: dict[int, str]) -> list[str]:
        return [heading_stack[level] for level in sorted(heading_stack)]

    def _extract_question_text(self, line: str) -> str:
        text = line.strip()
        if not text:
            return ""
        if self._is_structural_non_question_line(text):
            return ""

        markdown_heading = _HEADING_PATTERN.match(text)
        if markdown_heading:
            text = markdown_heading.group(2).strip()

        prefixed = _QUESTION_PREFIX_PATTERN.match(text)
        if prefixed:
            question = prefixed.group(1).strip()
            return question if self._looks_like_question(question) else question

        numbered = _NUMBERED_QUESTION_PATTERN.match(text)
        if numbered:
            question = numbered.group(1).strip()
            return question if self._looks_like_question(question) else ""

        return text if self._looks_like_question(text) else ""

    def _is_structural_non_question_line(self, line: str) -> bool:
        stripped = line.strip()
        if stripped.startswith("|"):
            return True
        if re.match(r"^[-*+]\s+", stripped):
            return True
        if re.match(r"^\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?$", stripped):
            return True
        return False

    def _should_use_qa_records(self, text: str, records: list[ChunkRecord]) -> bool:
        normalized_text_length = len(re.sub(r"\s+", "", text))
        if normalized_text_length == 0:
            return False

        qa_length = 0
        for record in records:
            question = str(record.metadata.get("question") or "")
            answer = str(record.metadata.get("answer") or "")
            qa_length += len(re.sub(r"\s+", "", question + answer))

        # FAQ/题库文档应由 QA 切片主导；混合教程文档如果只抽到少量问句，
        # 继续走通用 Markdown 切片，避免漏掉“7.1 缓存穿透”这类非问句章节。
        return (qa_length / normalized_text_length) >= 0.65

    def _looks_like_question(self, text: str) -> bool:
        cleaned = text.strip()
        if not cleaned or len(cleaned) > 120:
            return False
        if cleaned.endswith(("。", "；", ";")):
            return False
        if cleaned.endswith(("?", "？")):
            return True
        return any(term in cleaned for term in _QUESTION_HEADING_TERMS)

    def _strip_answer_prefix(self, line: str) -> str:
        match = _ANSWER_PREFIX_PATTERN.match(line.strip())
        if match:
            return match.group(1).strip()
        return line

    def _format_answer_lines(self, lines: list[str]) -> str:
        normalized: list[str] = []
        previous_blank = False
        for line in lines:
            stripped = line.strip()
            if not stripped:
                if normalized and not previous_blank:
                    normalized.append("")
                previous_blank = True
                continue
            normalized.append(stripped)
            previous_blank = False
        while normalized and not normalized[-1]:
            normalized.pop()
        return "\n".join(normalized).strip()

    def _protect_special_blocks(self, text: str) -> tuple[str, dict]:
        """
        将代码块（```...```）和连续表格行替换为占位符，
        防止递归切分从中间截断它们。

        Returns:
            (processed_text, protected_blocks)
            protected_blocks: {占位符 -> 原始内容}
        """
        protected_blocks: dict[str, str] = {}
        counter = [0]

        def make_placeholder(content: str) -> str:
            counter[0] += 1
            key = f"\x00PROTECTED_{counter[0]}\x00"
            protected_blocks[key] = content
            return key

        # 1-a. 保护代码块（```...```），支持嵌套语言标记
        result = []
        lines = text.split("\n")
        in_fence = False
        fence_lines: list[str] = []

        for line in lines:
            if _CODE_FENCE_PATTERN.match(line.strip()):
                if in_fence:
                    # 代码块结束
                    fence_lines.append(line)
                    block_text = "\n".join(fence_lines)
                    result.append(make_placeholder(block_text))
                    fence_lines = []
                    in_fence = False
                else:
                    # 代码块开始
                    in_fence = True
                    fence_lines = [line]
            elif in_fence:
                fence_lines.append(line)
            else:
                result.append(line)

        # 若文档末尾代码块未闭合，也一并保护
        if fence_lines:
            block_text = "\n".join(fence_lines)
            result.append(make_placeholder(block_text))

        processed = "\n".join(result)

        # 1-b. 保护连续表格（3 行以上连续 | 开头的行）
        def replace_table(match: re.Match) -> str:
            return make_placeholder(match.group(0))

        processed = re.sub(
            r"(\|[^\n]+\|\n){3,}",
            replace_table,
            processed,
        )

        return processed, protected_blocks

    def _restore_special_blocks(self, text: str, protected_blocks: dict) -> str:
        """将占位符还原为原始代码块 / 表格内容。"""
        for key, original in protected_blocks.items():
            text = text.replace(key, original)
        return text

    # ------------------------------------------------------------------
    # Step 2：递归切分（核心算法）
    # ------------------------------------------------------------------

    def _recursive_split(self, text: str, separators: list[str]) -> list[str]:
        """
        递归地按停顿符优先级切分文本。

        算法逻辑：
          1. 若文本长度 <= chunk_size，直接返回。
          2. 尝试用当前最高优先级的分隔符切分。
             - 若能切出合理的段落，将小段合并到 chunk_size 以内（带 overlap）。
             - 若某段仍超过 chunk_size，递归降级到下一个分隔符处理。
          3. 所有分隔符都无效时，按字符硬切（最后手段）。
        """
        text = text.strip()
        if not text:
            return []
        heading_sections = self._split_by_heading_boundaries(text)
        if len(heading_sections) > 1:
            chunks: list[str] = []
            for section in heading_sections:
                chunks.extend(self._recursive_split(section, separators))
            return chunks
        if len(text) <= self.chunk_size:
            return [text]

        for sep in separators:
            if sep == "":
                return self._hard_split(text)

            parts = text.split(sep)
            if len(parts) <= 1:
                continue

            chunks = self._merge_splits(parts, sep, separators)
            return chunks

        return self._hard_split(text)

    def _split_by_heading_boundaries(self, text: str) -> list[str]:
        """
        先按显式标题/题目边界切开，再考虑 chunk_size。
        题库类文档常由多个很短的问题组成，总长度可能低于 chunk_size，
        但这些问题仍不应该被合并成同一个检索片段。
        """
        sections: list[str] = []
        current_lines: list[str] = []

        for line in text.split("\n"):
            is_question_heading = bool(self._extract_question_text(line))
            if is_question_heading and current_lines:
                section = "\n".join(current_lines).strip()
                if section:
                    sections.append(section)
                current_lines = [line]
            else:
                current_lines.append(line)

        if current_lines:
            section = "\n".join(current_lines).strip()
            if section:
                sections.append(section)

        return sections

    def _merge_splits(self, parts: list[str], sep: str, separators: list[str]) -> list[str]:
        """
        将切分后的小片段重新合并为合适大小的 Chunk。

        策略：贪心合并，直到即将超出 chunk_size 时才截断形成新 Chunk。
        对仍然超大的片段，递归降级处理。
        """
        chunks: list[str] = []
        current_parts: list[str] = []
        current_len = 0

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
                if current_parts:
                    merged = sep.join(current_parts).strip()
                    if merged:
                        chunks.append(merged)
                    current_parts = []
                    current_len = 0

                next_seps = separators[separators.index(sep) + 1:] if sep in separators else [""]
                if not next_seps:
                    next_seps = [""]
                sub_chunks = self._recursive_split(part, next_seps)
                chunks.extend(sub_chunks)
                continue

            add_len = len(sep) + len(part) if current_parts else len(part)
            if current_len + add_len > self.chunk_size and current_parts:
                merged = sep.join(current_parts).strip()
                if merged:
                    chunks.append(merged)

                overlap_parts = self._extract_overlap(current_parts, sep)
                current_parts = overlap_parts + [part]
                current_len = len(sep.join(current_parts))
            else:
                current_parts.append(part)
                current_len += add_len

        if current_parts:
            merged = sep.join(current_parts).strip()
            if merged:
                chunks.append(merged)

        return [c for c in chunks if c.strip()]

    def _extract_overlap(self, parts: list[str], sep: str) -> list[str]:
        """
        从当前 parts 末尾提取不超过 chunk_overlap 字符的内容，
        作为下一个 Chunk 的记忆前缀。
        """
        if self.chunk_overlap == 0 or not parts:
            return []

        overlap_parts: list[str] = []
        total = 0
        for part in reversed(parts):
            part_len = len(part) + len(sep)
            if total + part_len > self.chunk_overlap:
                break
            overlap_parts.insert(0, part)
            total += part_len

        return overlap_parts

    def _hard_split(self, text: str) -> list[str]:
        """
        最后手段：按字符数硬切（保留 overlap）。
        只在所有停顿符都失效时才启用。
        """
        chunks: list[str] = []
        start = 0
        while start < len(text):
            end = min(start + self.chunk_size, len(text))
            chunks.append(text[start:end].strip())
            if end >= len(text):
                break
            start = max(end - self.chunk_overlap, start + 1)
        return [c for c in chunks if c.strip()]

    # ------------------------------------------------------------------
    # Step 4：动态上下文前置（Context Prepending）
    # ------------------------------------------------------------------

    def _build_records_with_context(
        self,
        chunks: list[str],
        original_text: str,
        source: str,
    ) -> list[ChunkRecord]:
        """
        遍历每个 Chunk，动态追踪当前所属的标题链，
        将其拼接到 embedding_text 最前端。

        原理：
          - 解析原始文档中所有标题（# / ## / ###...）的位置
          - 对每个 Chunk，在原始文档中定位其内容，
            找到其上方最近的标题层级链
          - 拼装 [上下文：L1标题 -> L2标题] \n\n 切片文本
        """
        heading_index = self._build_heading_index(original_text)

        records: list[ChunkRecord] = []
        current_headings: dict[int, str] = {}
        search_start = 0

        for chunk in chunks:
            if not chunk.strip():
                continue

            anchor = chunk[:80].strip()
            chunk_pos = original_text.find(anchor, search_start)
            if chunk_pos == -1:
                chunk_pos = search_start

            for pos, level, title in heading_index:
                if pos >= chunk_pos:
                    break
                for deeper_level in range(level + 1, 7):
                    current_headings.pop(deeper_level, None)
                current_headings[level] = title

            search_start = max(search_start, chunk_pos + len(anchor) - self.chunk_overlap)

            parent_context = self._format_parent_context(current_headings)

            if parent_context:
                embedding_text = f"[上下文：{parent_context}]\n\n{chunk}"
            else:
                embedding_text = chunk

            records.append(
                ChunkRecord(
                    raw_text=chunk,
                    embedding_text=embedding_text,
                    metadata={
                        "source": source,
                        "parent_context": parent_context,
                    },
                )
            )

        return records

    def _build_heading_index(self, text: str) -> list[tuple[int, int, str]]:
        """
        扫描文本，返回所有标题（含 Q&A）的位置信息。
        """
        index: list[tuple[int, int, str]] = []
        lines = text.split("\n")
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

    def _format_parent_context(self, headings: dict[int, str]) -> str:
        """
        将当前各级标题组装成可读的层级链字符串。

        示例：
          {1: "第一章 Redis是什么", 2: "1.2 能解决什么问题"}
          -> "第一章 Redis是什么 -> 1.2 能解决什么问题"
        """
        if not headings:
            return ""
        sorted_levels = sorted(headings.keys())
        return " -> ".join(headings[level] for level in sorted_levels)


# ---------------------------------------------------------------------------
# ② TwoStageRetriever：两阶段检索 + 重排
# ---------------------------------------------------------------------------

@runtime_checkable
class Reranker(Protocol):
    """
    重排器接口协议（鸭子类型）。
    任何实现了 rerank() 方法的对象都满足此接口，无需显式继承。
    """

    def rerank(self, query: str, texts: list[str], top_n: int) -> list[tuple[int, float]]:
        """
        对候选文本列表重排打分。

        Args:
            query:  用户查询
            texts:  候选文本列表（与 chunks 一一对应）
            top_n:  最终返回的数量

        Returns:
            List of (original_index, score)，按分数降序排列
        """
        ...


class KeywordReranker:
    """
    关键词覆盖率重排器（内置兜底实现）。
    不需要任何外部模型，纯 Python 实现。

    当没有配置 BGE-Reranker 等模型时自动启用，
    保证系统在无 GPU 环境下也能正常运行。
    """

    def rerank(self, query: str, texts: list[str], top_n: int) -> list[tuple[int, float]]:
        """
        基于查询词在文本中的覆盖率计算相关性分数。

        打分公式：
          score = (命中关键词数 / 总关键词数) * 归一化长度惩罚因子
        """
        query_terms = set(re.findall(r"[\w\u4e00-\u9fff]{2,}", query.lower()))
        if not query_terms:
            return [(i, 1.0) for i in range(min(top_n, len(texts)))]

        scored: list[tuple[int, float]] = []
        for idx, text in enumerate(texts):
            text_lower = text.lower()
            hits = sum(1 for term in query_terms if term in text_lower)
            coverage = hits / len(query_terms)

            # 长度惩罚：过短的片段适度降分（鼓励信息密度高的片段）
            length_factor = min(len(text) / 200, 1.0)

            score = coverage * 0.8 + length_factor * 0.2
            scored.append((idx, score))

        scored.sort(key=lambda x: -x[1])
        return scored[:top_n]


class BgeReranker:
    """
    BGE-Reranker 封装（开箱即用，需安装 FlagEmbedding）。

    推荐模型：
      - BAAI/bge-reranker-base   （轻量，CPU 可用）
      - BAAI/bge-reranker-large  （效果更好，需 GPU）

    安装方法：
      pip install FlagEmbedding

    使用示例：
      reranker = BgeReranker(model_name="BAAI/bge-reranker-base")
      retriever = TwoStageRetriever(reranker=reranker)
    """

    def __init__(self, model_name: str = "BAAI/bge-reranker-base"):
        self.model_name = model_name
        self._model = None  # 延迟加载，避免启动时报错

    def _load_model(self):
        if self._model is not None:
            return self._model
        try:
            from FlagEmbedding import FlagReranker  # type: ignore[import]
            self._model = FlagReranker(self.model_name, use_fp16=True)
        except ImportError as exc:
            raise RuntimeError(
                "BgeReranker 需要安装 FlagEmbedding：pip install FlagEmbedding"
            ) from exc
        return self._model

    def rerank(self, query: str, texts: list[str], top_n: int) -> list[tuple[int, float]]:
        model = self._load_model()
        # BGE Reranker 接受 [(query, text), ...] 格式的输入
        pairs = [(query, text) for text in texts]
        scores: list[float] = model.compute_score(pairs)
        indexed = sorted(enumerate(scores), key=lambda x: -x[1])
        return indexed[:top_n]


class TwoStageRetriever:
    """
    两阶段检索 + 重排引擎。

    第一阶段（粗排 / Recall）：
      - 在全量 Chunks 中，通过关键词覆盖 + 词频打分，
        快速筛选出 top_k 个候选（可替换为向量检索接口）

    第二阶段（精排 / Rerank）：
      - 对 top_k 候选调用 Reranker 进行精细打分，
        去除假阳性，最终只保留 final_top_n 个高质量片段

    这种两阶段设计是工业级 RAG 系统的标准范式：
      - 粗排保证召回率（不漏掉真正相关的片段）
      - 精排保证精准度（不把无关内容送给大模型）
    """

    def __init__(self, reranker: Reranker | None = None):
        """
        Args:
            reranker: 重排器实例。
                      传入 None 时自动使用内置的 KeywordReranker（无需 GPU）；
                      传入 BgeReranker() 可获得更高精度的重排效果。
        """
        self.reranker: Reranker = reranker if reranker is not None else KeywordReranker()

    def retrieve_and_rerank(
        self,
        query: str,
        chunks: list[dict],
        top_k: int = 10,
        final_top_n: int = 3,
        embed_fn=None,
    ) -> list[dict]:
        """
        执行完整的两阶段检索。

        Args:
            query:        用户查询字符串
            chunks:       DocumentProcessor.process() 输出的 List[dict]
            top_k:        第一阶段粗排保留数量（默认 10）
            final_top_n:  第二阶段精排最终返回数量（默认 3）
            embed_fn:     可选的向量化函数 (texts: list[str]) -> list[list[float]]
                          传入后第一阶段使用向量余弦相似度代替关键词粗排；
                          传入 None 时退化为纯关键词粗排。

        Returns:
            List[dict]，每个元素是 ChunkRecord.to_dict() 的结果，
            并附加了 rerank_score 字段，按分数降序排列。
        """
        if not chunks:
            return []

        # ---- 第一阶段：粗排 ----------------------------------------
        if embed_fn is not None:
            stage1_results = self._vector_recall(query, chunks, top_k, embed_fn)
        else:
            stage1_results = self._keyword_recall(query, chunks, top_k)

        if not stage1_results:
            return []

        # ---- 第二阶段：精排（Rerank） --------------------------------
        # 使用 embedding_text（含上下文前缀）参与重排，信息更完整
        candidate_texts = [c["embedding_text"] for c in stage1_results]
        ranked_indices = self.reranker.rerank(query, candidate_texts, top_n=final_top_n)

        final_results: list[dict] = []
        for original_idx, score in ranked_indices:
            chunk = dict(stage1_results[original_idx])  # 浅拷贝，避免污染原数据
            chunk["rerank_score"] = round(score, 6)
            final_results.append(chunk)

        return final_results

    # ------------------------------------------------------------------
    # 第一阶段内部实现
    # ------------------------------------------------------------------

    def _keyword_recall(self, query: str, chunks: list[dict], top_k: int) -> list[dict]:
        """
        关键词粗排：BM25-like 的简化实现。

        打分逻辑：
          - 提取查询中所有长度 >= 2 的词语（支持中英文混合）
          - 计算每个 chunk 的 embedding_text 中命中词语数 × 词长权重
          - 返回分数最高的 top_k 个 chunk
        """
        terms = re.findall(r"[\w\u4e00-\u9fff]{2,}", query.lower())
        if not terms:
            return chunks[:top_k]

        scored: list[tuple[float, dict]] = []
        for chunk in chunks:
            text = chunk.get("embedding_text", "").lower()
            score = 0.0
            for term in terms:
                if term in text:
                    score += len(term) * 0.5 if len(term) >= 4 else 1.0
            if score > 0:
                scored.append((score, chunk))

        scored.sort(key=lambda x: -x[0])
        return [chunk for _, chunk in scored[:top_k]]

    def _vector_recall(
        self,
        query: str,
        chunks: list[dict],
        top_k: int,
        embed_fn,
    ) -> list[dict]:
        """
        向量粗排：余弦相似度召回。

        使用 embedding_text（含上下文前缀）计算向量，
        比仅使用 raw_text 效果更好。

        Args:
            embed_fn: (texts: list[str]) -> list[list[float]]
                      兼容 DoubaoClient.embedding() 的接口签名
        """
        try:
            all_texts = [query] + [c.get("embedding_text", "") for c in chunks]
            all_vectors = embed_fn(all_texts)
        except Exception:
            return self._keyword_recall(query, chunks, top_k)

        if not all_vectors or len(all_vectors) < 2:
            return self._keyword_recall(query, chunks, top_k)

        query_vector = all_vectors[0]
        chunk_vectors = all_vectors[1:]

        scored: list[tuple[float, dict]] = []
        for chunk, vector in zip(chunks, chunk_vectors):
            sim = _cosine_similarity(query_vector, vector)
            if sim > 0:
                scored.append((sim, chunk))

        scored.sort(key=lambda x: -x[0])
        return [chunk for _, chunk in scored[:top_k]]


# ---------------------------------------------------------------------------
# 工具函数
# ---------------------------------------------------------------------------

def _cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    """计算两个向量的余弦相似度（纯 Python 实现，无需 numpy）。"""
    if not vec_a or not vec_b:
        return 0.0
    size = min(len(vec_a), len(vec_b))
    dot = sum(a * b for a, b in zip(vec_a[:size], vec_b[:size]))
    norm_a = sum(v * v for v in vec_a[:size]) ** 0.5
    norm_b = sum(v * v for v in vec_b[:size]) ** 0.5
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)
