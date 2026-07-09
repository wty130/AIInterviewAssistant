# Interview Scoring Rubric Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Upgrade answer evaluation from a single model score to a structured rubric with per-dimension scores, explainable feedback, and local fallback support.

**Architecture:** Extend `interview_answers` with `rubric_scores_json`, update schemas and service mapping, strengthen the answer evaluation prompt to require rubric scores, and display those scores in the existing interview feedback card. Keep the current answer flow and API shape backward compatible by adding optional fields.

**Tech Stack:** FastAPI, SQLAlchemy, Alembic, Pydantic, PostgreSQL, React, TypeScript, MUI, SCSS, standard-library `unittest`.

---

## File Map

- Modify: `backend/app/modules/interview/models.py`
- Modify: `backend/app/modules/interview/schemas.py`
- Modify: `backend/app/modules/interview/service.py`
- Modify: `backend/app/modules/ai/interview_prompts.py`
- Create: `backend/alembic/versions/7d3a4f8b2c19_add_interview_answer_rubric.py`
- Modify: `backend/tests/test_interview_service.py`
- Modify: `frontend/src/types/interview.ts`
- Modify: `frontend/src/pages/InterviewPage.tsx`
- Modify: `frontend/src/styles/interview.scss`

---

### Task 1: Persist Rubric Scores

**Files:**
- Test: `backend/tests/test_interview_service.py`
- Modify: `backend/app/modules/interview/models.py`
- Modify: `backend/app/modules/interview/schemas.py`
- Modify: `backend/app/modules/interview/service.py`
- Create: `backend/alembic/versions/7d3a4f8b2c19_add_interview_answer_rubric.py`

- [x] **Step 1: Write failing service test**

Add a test to `InterviewServiceTest`:

```python
def test_evaluate_answer_persists_rubric_scores(self):
    session = self._create_analyzed_session()
    questions = add_interview_questions(
        self.db,
        session.id,
        [
            InterviewQuestionCreate(
                question="请介绍你在 FastAPI 项目中的职责。",
                category="项目深挖",
                difficulty="中等",
                reference_points_json=["职责边界", "技术选型", "量化结果"],
                sort_order=0,
            )
        ],
    )

    def fake_ai_chat(_system_prompt, _user_prompt):
        return {
            "score": 81,
            "feedback": "回答覆盖了职责和技术选型，但量化结果不足。",
            "rubricScores": {
                "relevance": 88,
                "structure": 78,
                "technicalDepth": 82,
                "projectSpecificity": 86,
                "measurableOutcome": 70,
            },
            "strengths": ["能说明个人职责", "能解释技术选型"],
            "weaknesses": ["缺少量化指标"],
            "followUpQuestion": "这个项目上线后带来了哪些可量化收益？",
        }

    answer = evaluate_interview_answer(
        self.db,
        session.id,
        InterviewAnswerCreate(
            question_id=questions[0].id,
            answer_text="我负责接口设计和数据库建模，并参与 FastAPI 服务拆分。",
        ),
        ai_chat=fake_ai_chat,
    )

    self.assertEqual(answer.rubric_scores_json["relevance"], 88)
    self.assertEqual(answer.rubric_scores_json["measurableOutcome"], 70)
```

- [x] **Step 2: Run test to verify it fails**

Run:

```powershell
& 'C:\Users\Administrator\AppData\Local\Programs\Python\Python312\python.exe' -m unittest tests.test_interview_service.InterviewServiceTest.test_evaluate_answer_persists_rubric_scores -v
```

Expected: fails because `InterviewAnswerOut` has no `rubric_scores_json`.

- [x] **Step 3: Add model, schema, and mapping**

Add `rubric_scores_json = Column(JSON, nullable=True)` to `InterviewAnswer`.

Add to `InterviewAnswerOut`:

```python
rubric_scores_json: Optional[Any] = None
```

In `evaluate_interview_answer`, normalize `rubricScores` or `rubric_scores_json` into snake-case keys:

```python
rubric_scores = _normalize_rubric_scores(
    result.get("rubricScores") or result.get("rubric_scores_json") or {}
)
```

Save `rubric_scores_json=rubric_scores` and include it in `_answer_to_out`.

- [x] **Step 4: Add Alembic migration**

Create `backend/alembic/versions/7d3a4f8b2c19_add_interview_answer_rubric.py`:

```python
"""Add interview answer rubric scores

Revision ID: 7d3a4f8b2c19
Revises: 4b8d2a1f6c90
Create Date: 2026-07-02 00:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "7d3a4f8b2c19"
down_revision: Union[str, Sequence[str], None] = "4b8d2a1f6c90"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("interview_answers", sa.Column("rubric_scores_json", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("interview_answers", "rubric_scores_json")
```

- [x] **Step 5: Run test to verify it passes**

Run the same unittest command. Expected: test passes.

---

### Task 2: Make AI And Fallback Return Rubric Scores

**Files:**
- Test: `backend/tests/test_interview_service.py`
- Modify: `backend/app/modules/ai/interview_prompts.py`
- Modify: `backend/app/modules/interview/service.py`

- [x] **Step 1: Write failing prompt and fallback tests**

Add assertions:

```python
def test_answer_prompt_requires_rubric_scores(self):
    prompt = build_answer_evaluation_prompt(
        question="请介绍你的 FastAPI 项目。",
        answer_text="我负责接口设计。",
        reference_points=["接口设计", "量化结果"],
    )

    self.assertIn("rubricScores", prompt)
    self.assertIn("relevance", prompt)
    self.assertIn("measurableOutcome", prompt)
```

Extend the existing fallback test:

```python
self.assertIsNotNone(answer.rubric_scores_json)
self.assertIn("relevance", answer.rubric_scores_json)
self.assertIn("technicalDepth", answer.rubric_scores_json)
```

- [x] **Step 2: Run tests to verify they fail**

Run:

```powershell
& 'C:\Users\Administrator\AppData\Local\Programs\Python\Python312\python.exe' -m unittest tests.test_interview_service -v
```

Expected: prompt and fallback rubric assertions fail.

- [x] **Step 3: Update prompt**

Add rubric requirements to `build_answer_evaluation_prompt`:

```text
- rubricScores 必须包含 relevance、structure、technicalDepth、projectSpecificity、measurableOutcome，均为 0 到 100 的整数。
- score 应该综合这些维度，不能和 rubricScores 明显矛盾。
```

Update output JSON shape to include:

```json
"rubricScores": {
  "relevance": 85,
  "structure": 78,
  "technicalDepth": 82,
  "projectSpecificity": 88,
  "measurableOutcome": 70
}
```

- [x] **Step 4: Update fallback**

Change `_build_local_answer_evaluation` so it returns the same `rubricScores` keys. Keep the existing feedback text but make the score the rounded average of local rubric values.

- [x] **Step 5: Run backend tests**

Run:

```powershell
& 'C:\Users\Administrator\AppData\Local\Programs\Python\Python312\python.exe' -m unittest discover -s tests -v
```

Expected: all backend tests pass.

---

### Task 3: Display Rubric Scores In Frontend

**Files:**
- Modify: `frontend/src/types/interview.ts`
- Modify: `frontend/src/pages/InterviewPage.tsx`
- Modify: `frontend/src/styles/interview.scss`

- [x] **Step 1: Add TypeScript type**

Add to `InterviewAnswer`:

```typescript
rubric_scores_json?: {
  relevance?: number
  structure?: number
  technicalDepth?: number
  projectSpecificity?: number
  measurableOutcome?: number
}
```

- [x] **Step 2: Render rubric score rows**

In the feedback panel, render compact rows when `activeAnswer.rubric_scores_json` exists:

```tsx
const rubricLabels = [
  ['relevance', '相关性'],
  ['structure', '结构表达'],
  ['technicalDepth', '技术深度'],
  ['projectSpecificity', '项目真实性'],
  ['measurableOutcome', '量化结果'],
] as const
```

Use MUI `LinearProgress` for each dimension, with text labels and scores.

- [x] **Step 3: Add SCSS**

Add `.interview-rubric` and `.interview-rubric__row` styles using a dense, readable layout.

- [x] **Step 4: Run frontend typecheck**

Run:

```powershell
& 'C:\nvm4w\nodejs\pnpm.CMD' run typecheck
```

Expected: no TypeScript errors.

---

### Task 4: Apply Migration And Verify End-To-End

**Files:**
- No source files beyond previous tasks.

- [x] **Step 1: Apply migration**

Run:

```powershell
& 'C:\Users\Administrator\AppData\Local\Programs\Python\Python312\python.exe' -m alembic upgrade head
```

Expected: current revision is `7d3a4f8b2c19`.

- [x] **Step 2: Verify API response contains rubric scores**

Use an analyzed resume and existing interview question, or create a session through the API. Submit one answer through `/api/interviews/{session_id}/answers/evaluate` and verify the JSON response contains `rubric_scores_json`.

- [x] **Step 3: Build frontend**

Run:

```powershell
& 'C:\nvm4w\nodejs\pnpm.CMD' run build
```

Expected: build succeeds.

---

## Self-Review

- Spec coverage: covers persistence, AI prompt, fallback, API response, and frontend display.
- Placeholder scan: no TBD/TODO placeholders are intentionally left.
- Type consistency: backend stores `rubric_scores_json`; frontend consumes `rubric_scores_json` with camelCase inner keys matching prompt output.
