"""修复 service.py 里被压成一行的 _rank_chunks_by_keywords 函数"""
import re

file = r'd:\xm\backend\app\modules\knowledge\service.py'
with open(file, encoding='utf-8') as f:
    content = f.read()

# 找到压缩行：以 def _rank_chunks_by_keywords(\\n 开头
start_marker = 'def _rank_chunks_by_keywords(\\n'
end_marker = '\n    return scored\n'

idx = content.find(start_marker)
if idx < 0:
    print('ERROR: cannot find broken function')
    exit(1)

end_idx = content.find(end_marker, idx)
if end_idx < 0:
    print('ERROR: cannot find end marker')
    exit(1)

end_idx += len(end_marker)  # include the "return scored\n"

good_func = '''def _rank_chunks_by_keywords(
    rows: list[tuple[DocumentChunk, KnowledgeDocument]],
    queries: list[str],
) -> list[tuple[DocumentChunk, KnowledgeDocument, float]]:
    query_text = " ".join(queries)
    terms = _extract_search_terms(query_text)
    required_ascii_terms = _extract_ascii_search_terms(query_text)
    if not terms:
        return []

    long_terms = [t for t in terms if len(t) >= 4]
    short_terms = [t for t in terms if len(t) < 4]
    # 长词数 > 1 时要求命中过半，避免顺带一提就蹭分（Q&A 文档中问题原文嵌入导致误召回）
    min_long_hits = max(1, len(long_terms) // 2) if len(long_terms) > 1 else 1

    scored: list[tuple[DocumentChunk, KnowledgeDocument, float]] = []
    for chunk, document in rows:
        search_text = _chunk_search_text(chunk).lower()

        # ASCII 必须词过滤
        if len(required_ascii_terms) >= 2:
            ascii_hits = [term for term in required_ascii_terms if term in search_text]
            if len(ascii_hits) < 2:
                continue

        # 长词命中数量门槛过滤：必须命中 min_long_hits 个长词
        long_hits = [t for t in long_terms if t in search_text]
        if len(long_hits) < min_long_hits:
            continue

        score = 0.0

        # 长词：按词长指数加成
        for term in long_hits:
            if len(term) >= 6:
                score += 12.0
            elif len(term) >= 5:
                score += 8.0
            else:
                score += 5.0

        # 短词：最多贡献与长词等量的分
        short_score = sum(1.0 for t in short_terms if t in search_text)
        if long_terms:
            short_score = min(short_score, score)
        score += short_score

        # 命中率奖励：80%+ 命中率奖励 50%，60%+ 奖励 20%
        hit_ratio = len(long_hits) / len(long_terms) if long_terms else 0
        if hit_ratio >= 0.8:
            score *= 1.5
        elif hit_ratio >= 0.6:
            score *= 1.2

        if score > 0:
            scored.append((chunk, document, score))

    scored.sort(key=lambda item: (-item[2], item[0].chunk_index))
    return scored
'''

new_content = content[:idx] + good_func + content[end_idx:]
with open(file, 'w', encoding='utf-8') as f:
    f.write(new_content)
print('OK - function replaced')

# 验证语法
import ast
try:
    ast.parse(new_content)
    print('Syntax check PASSED')
except SyntaxError as e:
    print(f'Syntax ERROR: {e}')
