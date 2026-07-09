import re

text = """N-gram 是一种基于统计概率的语言模型方法...

两个致命缺陷：

1. 数据稀疏：没见过的词...

2. 短视（不长记性）：通常只能往回看 2-3 个词...

102. 神经网络的基本结构是什么？每一层的作用？
神经网络由三层组成：

1. 输入层（Input Layer）：接收原始数据...
"""

def is_heading(text: str) -> bool:
    first_line = text.strip().split('\n')[0]
    if re.match(r"^(#{1,6})\s+(.+)$", first_line):
        return True
    if re.match(r"^\d+[\.、]\s*.+", first_line) and len(first_line) < 100:
        return True
    return False

parts = text.split('\n\n')
for p in parts:
    print(f"[{is_heading(p)}] {repr(p[:50])}")
