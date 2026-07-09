import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
sys.path.insert(0, '.')

from app.core.database import SessionLocal
from app.modules.knowledge.models import DocumentChunk, KnowledgeDocument
from app.modules.knowledge.service import _cosine_similarity
from app.modules.ai.client import embed_texts

db = SessionLocal()
query = '神经网络的基本结构是什么？每一层的作用？'

AI_KB = 'd1d56cf4-7ef1-4c7f-9fbe-c8944b717754'
rows = (
    db.query(DocumentChunk, KnowledgeDocument)
    .join(KnowledgeDocument, DocumentChunk.document_id == KnowledgeDocument.id)
    .filter(KnowledgeDocument.knowledge_base_id == AI_KB)
    .all()
)

qvec = embed_texts([query])[0]

all_scored = []
for chunk, doc in rows:
    if not chunk.embedding:
        continue
    cvec = [float(v) for v in chunk.embedding]
    score = _cosine_similarity(qvec, cvec)
    all_scored.append((score, chunk))

all_scored.sort(reverse=True)

print('全量排名 TOP 10:')
for score, chunk in all_scored[:10]:
    has_layers = any(k in chunk.content for k in ['输入层', '隐藏层', '输出层', 'Input Layer', 'Hidden'])
    flag = '*** ' if has_layers else '    '
    print(f'{flag}score={score:.4f} | {repr(chunk.content[:80])}')

print()
print('包含输入层/隐藏层关键词的 chunk:')
for score, chunk in all_scored:
    if any(k in chunk.content for k in ['输入层', '隐藏层', 'Input Layer']):
        print(f'score={score:.4f} rank#{all_scored.index((score,chunk))+1} | {repr(chunk.content[:120])}')

db.close()
