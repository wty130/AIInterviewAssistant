# Mock Interview MVP Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the Phase 7 mock interview MVP so a user can start an interview from an analyzed resume, answer generated questions, and persist feedback.

**Architecture:** Add a new backend `interview` module beside the existing `resume` module. Persist interview sessions, questions, and answers in PostgreSQL through SQLAlchemy/Alembic, expose FastAPI routes under `/api/interviews`, then add frontend API/types and a text-first interview UI.

**Tech Stack:** FastAPI, SQLAlchemy, Alembic, Pydantic, PostgreSQL, React, TypeScript, MUI, SCSS, standard-library `unittest` for backend tests.

**Status 2026-06-29:** Core Phase 7 implementation is complete. Backend models, migrations, service/router, AI question generation, answer evaluation, frontend API/types, interview entry, setup dialog, and text interview page are implemented. Development fallback is available when AI calls fail. Remaining work is end-to-end regression plus token-cost optimization before starting Phase 8.

---

## File Map

- Create: `backend/app/modules/interview/models.py`
- Create: `backend/app/modules/interview/schemas.py`
- Create: `backend/app/modules/interview/service.py`
- Create: `backend/app/modules/interview/router.py`
- Create: `backend/app/modules/interview/__init__.py`
- Create: `backend/tests/test_interview_service.py`
- Create: `backend/alembic/versions/9f2a6c1d8b21_add_interview_tables.py`
- Modify: `backend/app/main.py`
- Modify: `backend/alembic/env.py`
- Modify: `backend/app/modules/ai/prompts.py`
- Create: `frontend/src/api/interview.ts`
- Create: `frontend/src/types/interview.ts`
- Create: `frontend/src/pages/InterviewPage.tsx`
- Create: `frontend/src/components/InterviewSetupDialog.tsx`
- Create: `frontend/src/styles/interview.scss`
- Modify: `frontend/src/pages/LibraryPage.tsx`
- Modify: `frontend/src/components/ResumeTable.tsx`
- Modify: `frontend/src/components/ResumeRow.tsx`
- Modify: `frontend/src/App.tsx`
- Modify: `frontend/src/data/navigation.ts`

---

### Task 1: Backend Interview Data Model

**Files:**
- Test: `backend/tests/test_interview_service.py`
- Create: `backend/app/modules/interview/models.py`
- Create: `backend/app/modules/interview/schemas.py`
- Create: `backend/app/modules/interview/service.py`
- Create: `backend/app/modules/interview/__init__.py`
- Modify: `backend/alembic/env.py`
- Create: `backend/alembic/versions/9f2a6c1d8b21_add_interview_tables.py`

- [x] **Step 1: Write failing model/service tests**

Use `unittest` and an in-memory SQLite database so no extra test dependency is needed. Test that creating a session requires an analyzed resume and persists the session.

Run:

```powershell
& 'C:\Users\Administrator\AppData\Local\Programs\Python\Python312\python.exe' -m unittest backend.tests.test_interview_service -v
```

Expected before implementation: import failure for `app.modules.interview`.

- [x] **Step 2: Implement SQLAlchemy models**

Define:

```text
InterviewSession
InterviewQuestion
InterviewAnswer
```

Use string UUID primary keys, `DateTime(timezone=True)`, `JSON` for structured arrays/objects, and cascade deletes from session to questions/answers.

- [x] **Step 3: Implement Pydantic schemas**

Define request/response models for:

```text
InterviewCreate
InterviewSessionOut
InterviewQuestionOut
InterviewAnswerCreate
InterviewAnswerOut
InterviewDetailOut
```

- [x] **Step 4: Implement minimal service**

Implement:

```python
create_interview_session(db, payload)
list_interview_sessions(db)
get_interview_session(db, session_id)
```

The first version should not call AI. It only validates resume existence and status, creates the session, and returns it.

- [x] **Step 5: Add Alembic migration**

Create the three interview tables with foreign keys:

```text
interview_sessions.resume_id -> resumes.id
interview_questions.session_id -> interview_sessions.id
interview_answers.session_id -> interview_sessions.id
interview_answers.question_id -> interview_questions.id
```

- [x] **Step 6: Verify tests pass**

Run:

```powershell
& 'C:\Users\Administrator\AppData\Local\Programs\Python\Python312\python.exe' -m unittest backend.tests.test_interview_service -v
```

Expected: all tests pass.

---

### Task 2: Backend Interview API

**Files:**
- Create: `backend/app/modules/interview/router.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/test_interview_service.py`

- [x] **Step 1: Add failing service tests for questions and answers**

Test:

```text
add_interview_questions stores ordered questions
submit_interview_answer stores score and feedback
```

- [x] **Step 2: Implement service functions**

Implement:

```python
add_interview_questions(db, session_id, questions)
submit_interview_answer(db, session_id, payload)
get_interview_messages(db, session_id)
finish_interview_session(db, session_id)
```

- [x] **Step 3: Add FastAPI routes**

Expose:

```text
POST /api/interviews
GET  /api/interviews
GET  /api/interviews/{session_id}
POST /api/interviews/{session_id}/questions
POST /api/interviews/{session_id}/answers
GET  /api/interviews/{session_id}/messages
POST /api/interviews/{session_id}/finish
```

For MVP, `/questions` can accept generated question payloads directly. AI generation is added in Task 3.

- [x] **Step 4: Include router in app**

Register:

```python
app.include_router(interview_router, prefix="/api/interviews", tags=["interviews"])
```

- [x] **Step 5: Verify app imports**

Run:

```powershell
& 'C:\Users\Administrator\AppData\Local\Programs\Python\Python312\python.exe' -c "from app.main import app; print(app.title)"
```

Expected: prints the FastAPI app name without errors.

---

### Task 3: AI Prompt Integration

**Files:**
- Modify: `backend/app/modules/ai/prompts.py`
- Modify: `backend/app/modules/interview/service.py`
- Test: `backend/tests/test_interview_service.py`

- [x] **Step 1: Add prompt builders**

Add pure functions:

```python
build_interview_questions_prompt(resume_text, analysis_json, target_role, difficulty, question_count, existing_questions)
build_answer_evaluation_prompt(question, answer_text, reference_points)
```

- [x] **Step 2: Add tests for prompt content**

Verify the prompt includes target role, difficulty, resume analysis, and required JSON shape.

- [x] **Step 3: Add AI-backed generation functions**

Implement service functions that call the existing AI client and normalize JSON:

```python
generate_interview_questions(db, session_id, question_count)
evaluate_interview_answer(db, session_id, payload)
```

- [x] **Step 4: Keep deterministic fallback for local testing**

If AI call fails, return a clear HTTP error. Do not silently insert fake AI content.

---

### Task 4: Frontend Types And API Client

**Files:**
- Create: `frontend/src/types/interview.ts`
- Create: `frontend/src/api/interview.ts`

- [x] **Step 1: Add TypeScript domain types**

Define session, question, answer, message, and request types matching backend JSON.

- [x] **Step 2: Add API methods**

Implement:

```typescript
createInterviewSession()
listInterviewSessions()
getInterviewSession()
generateInterviewQuestions()
submitInterviewAnswer()
finishInterviewSession()
```

- [x] **Step 3: Run typecheck**

Run:

```powershell
& 'C:\nvm4w\nodejs\pnpm.CMD' run typecheck
```

Expected: no TypeScript errors.

---

### Task 5: Frontend Interview Entry

**Files:**
- Create: `frontend/src/components/InterviewSetupDialog.tsx`
- Modify: `frontend/src/pages/LibraryPage.tsx`
- Modify: `frontend/src/components/ResumeTable.tsx`
- Modify: `frontend/src/components/ResumeRow.tsx`

- [x] **Step 1: Add "开始面试" action for analyzed resumes**

Only show or enable the action when `resume.status === 'analyzed'`.

- [x] **Step 2: Add setup dialog**

Fields:

```text
targetRole
difficulty
questionCount
```

Defaults:

```text
targetRole = "Java 后端开发"
difficulty = "中等"
questionCount = 3
```

- [x] **Step 3: Create session then navigate to interview page**

After submit, call `createInterviewSession`, then open `/interviews/{sessionId}`.

---

### Task 6: Frontend Interview Page

**Files:**
- Create: `frontend/src/pages/InterviewPage.tsx`
- Create: `frontend/src/styles/interview.scss`
- Modify: `frontend/src/App.tsx`
- Modify: `frontend/src/data/navigation.ts`

- [x] **Step 1: Add route-like state support**

The current app does not use React Router. Follow existing navigation patterns and add an interview page state or minimal URL-based page switch if already present.

- [x] **Step 2: Build chat-style interview UI**

Show:

```text
question card
answer textarea
submit button
feedback card
next question button
finish button
```

- [x] **Step 3: Load session detail**

Fetch `GET /api/interviews/{session_id}` and render current question/answers.

- [x] **Step 4: Submit answer**

Call `submitInterviewAnswer`, store returned feedback, and allow moving to the next question.

- [x] **Step 5: Run typecheck**

Run:

```powershell
& 'C:\nvm4w\nodejs\pnpm.CMD' run typecheck
```

Expected: no TypeScript errors.

---

### Task 7: End-To-End Verification

**Files:**
- No new files.

- [x] **Step 1: Apply migration**

Run:

```powershell
& 'C:\Users\Administrator\AppData\Local\Programs\Python\Python312\python.exe' -m alembic upgrade head
```

Expected: migration completes and tables exist.

- [x] **Step 2: Restart backend if needed**

Run uvicorn from `backend/` if the old process is still serving stale code.

- [x] **Step 3: Verify backend endpoints**

Use local PostgreSQL and an existing analyzed resume to create a session.

Verified on 2026-07-02 with FastAPI `TestClient` against local PostgreSQL: created a session from an analyzed resume, generated 3 questions through the development fallback, evaluated one answer, and finished the session.

- [ ] **Step 4: Verify frontend flow**

Open `http://127.0.0.1:5173/`, start an interview from an analyzed resume, answer one question, and confirm feedback is persisted.

Pending: Vite can start and serve HTTP 200 in a foreground verification command, but this environment did not keep the frontend dev server alive in a reusable background process for browser automation.

---

## Self-Review

- Spec coverage: covers Phase 7 data model, APIs, frontend entry, chat UI, AI prompt strategy, and PostgreSQL verification.
- Placeholder scan: no TBD/TODO placeholders are intentionally left.
- Type consistency: session/question/answer naming is consistent across backend and frontend sections.

## Next Work

- Use `resume_analysis.usage_json` to measure one fresh AI resume analysis.
- Re-run frontend flow verification after the dev server can be kept alive for browser automation.
