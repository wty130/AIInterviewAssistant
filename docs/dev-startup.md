# Development Startup Notes

Use this command from the project root on Windows:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\start-dev.ps1
```

The script starts both services with the absolute runtimes that worked on this machine. The backend runs
through `scripts/run-backend-dev.py`, which restarts uvicorn when files under `backend/app` change:

```powershell
C:\Users\Administrator\AppData\Local\Programs\Python\Python312\python.exe D:\xm\scripts\run-backend-dev.py
C:\nvm4w\nodejs\node.exe D:\xm\frontend\node_modules\vite\bin\vite.js --host 127.0.0.1 --port 5173
```

Backend setup and checks (from `backend/`):

```powershell
python -m pip install -r requirements-dev.txt   # runtime dependencies plus watchfiles and ruff
python db_setup.py                              # create the database named in DATABASE_URL if missing
python -m alembic upgrade head                  # apply migrations
python -m ruff check .                          # lint (configured in pyproject.toml)
python -m unittest discover -s tests -t .       # tests
```

Frontend checks (from `frontend/`): `npx tsc --noEmit -p .`, `npx eslint src`, `npx vite build`.

Set `LOG_LEVEL` in `backend/.env` to change application log verbosity (default `INFO`).

Service URLs:

- Backend API: http://127.0.0.1:8000
- Backend health check: http://127.0.0.1:8000/api/health
- Frontend: http://127.0.0.1:5173

Logs:

- Backend stdout: `backend/backend.codex.out.log`
- Backend stderr: `backend/backend.codex.err.log`
- Frontend stdout: `frontend/frontend.codex.out.log`
- Frontend stderr: `frontend/frontend.codex.err.log`

Notes for Codex:

- Long-running background processes started inside the sandbox can be cleaned up when the shell command exits.
- To keep dev services running from Codex, start them outside the sandbox with the command above.
- Avoid relying on `pnpm.ps1`; this machine blocks PowerShell script shims by execution policy.
- Avoid relying on `node` or `python` from PATH when running outside the sandbox; use the absolute paths above.

