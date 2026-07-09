INTERVIEW_SYSTEM_PROMPT = """你是一名严格、专业、但表达清晰的技术面试官。
你必须只输出合法 JSON，不要输出 Markdown 代码块，也不要输出解释性前后缀。
"""


def build_interview_questions_prompt(
    resume_text: str,
    analysis_json: dict,
    target_role: str,
    difficulty: str,
    question_count: int,
    existing_questions: list[str] | None = None,
) -> str:
    existing_questions = existing_questions or []
    return f"""请基于候选人的简历和简历分析报告，生成 {question_count} 道定制化模拟面试题。

要求：
- 目标岗位：{target_role}
- 难度：{difficulty}
- 问题必须紧扣候选人的真实经历，不要生成泛泛的八股题。
- 问题要覆盖项目经历、技术能力、工程判断、表达深度。
- 不要重复已问过的问题。
- 每道题必须给出考察点 referencePoints。

已问过的问题：
{existing_questions}

简历分析报告：
{analysis_json}

简历原文：
{resume_text}

请严格输出如下 JSON 结构：
{{
  "questions": [
    {{
      "question": "问题文本",
      "category": "项目深挖/技术能力/工程实践/行为面试",
      "difficulty": "{difficulty}",
      "referencePoints": ["考察点1", "考察点2"]
    }}
  ]
}}
"""


def build_answer_evaluation_prompt(
    question: str,
    answer_text: str,
    reference_points: list[str] | None = None,
) -> str:
    reference_points = reference_points or []
    return f"""请作为技术面试官评估候选人的回答。

面试问题：
{question}

考察点：
{reference_points}

候选人回答：
{answer_text}

评分要求：
- score 是 0 到 100 的整数。
- rubricScores 必须包含 relevance、structure、technicalDepth、projectSpecificity、measurableOutcome，均为 0 到 100 的整数。
- score 应该综合 rubricScores，不能和各维度分数明显矛盾。
- relevance 评价回答是否正面回应问题并覆盖考察点。
- structure 评价表达是否有清晰背景、行动和结果。
- technicalDepth 评价技术原理、取舍、边界和风险说明是否充分。
- projectSpecificity 评价回答是否结合真实项目细节，而不是泛泛而谈。
- measurableOutcome 评价是否给出指标、规模、效果或验证方式。
- feedback 要指出回答是否命中考察点。
- strengths 写具体优点，不要空泛。
- weaknesses 写具体不足。
- followUpQuestion 生成一个自然的追问。

请严格输出如下 JSON 结构：
{{
  "score": 82,
  "feedback": "整体评价",
  "rubricScores": {{
    "relevance": 85,
    "structure": 78,
    "technicalDepth": 82,
    "projectSpecificity": 88,
    "measurableOutcome": 70
  }},
  "strengths": ["优点1", "优点2"],
  "weaknesses": ["不足1", "不足2"],
  "followUpQuestion": "追问问题"
}}
"""
