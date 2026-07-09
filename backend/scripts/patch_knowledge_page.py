"""替换 KnowledgePage.tsx 中的 handleDeleteDocument 函数"""
import re

file = r'd:\xm\frontend\src\pages\KnowledgePage.tsx'

with open(file, encoding='utf-8') as f:
    content = f.read()

# 旧函数（用正则匹配，避免引号问题）
old_pattern = re.compile(
    r'  async function handleDeleteDocument\(document: KnowledgeDocumentRow\) \{.*?\n  \}',
    re.DOTALL
)

new_func = '''  function handleDeleteDocument(document: KnowledgeDocumentRow) {
    setDeleteTarget(document)
  }

  async function confirmDelete() {
    if (!deleteTarget) return
    setIsDeleting(true)
    setError(null)
    try {
      await deleteKnowledgeDocument(deleteTarget.id)
      setDocumentsByBaseId((current) => ({
        ...current,
        [deleteTarget.knowledge_base_id]: (current[deleteTarget.knowledge_base_id] ?? []).filter(
          (item) => item.id !== deleteTarget.id,
        ),
      }))
      setBases((current) =>
        current.map((base) =>
          base.id === deleteTarget.knowledge_base_id
            ? {
                ...base,
                document_count: Math.max(0, base.document_count - 1),
                chunk_count: Math.max(0, base.chunk_count - deleteTarget.chunk_count),
              }
            : base,
        ),
      )
      setDeleteTarget(null)
    } catch (deleteError) {
      setError(deleteError instanceof Error ? deleteError.message : '删除知识库文件失败')
    } finally {
      setIsDeleting(false)
    }
  }'''

match = old_pattern.search(content)
if match:
    print(f"找到旧函数，位置 {match.start()}~{match.end()}")
    new_content = content[:match.start()] + new_func + content[match.end():]
    with open(file, 'w', encoding='utf-8') as f:
        f.write(new_content)
    print("✅ 替换成功")
else:
    print("❌ 未找到目标函数，请检查")
    # 打印附近内容辅助调试
    idx = content.find('handleDeleteDocument')
    if idx >= 0:
        print(f"找到函数名在 {idx}，附近内容：")
        print(repr(content[idx:idx+200]))
