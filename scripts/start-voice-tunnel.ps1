# Expose the backend for voice interviews: Volcengine calls /api/voice/llm on VOICE_PUBLIC_BASE_URL.
# The traffic policy denies every other path, so the rest of the API stays private.
$ErrorActionPreference = "Stop"

$envFile = Join-Path $PSScriptRoot "..\backend\.env"
$line = Get-Content $envFile | Where-Object { $_ -match '^\s*VOICE_PUBLIC_BASE_URL\s*=' } | Select-Object -First 1
if (-not $line) {
  throw "VOICE_PUBLIC_BASE_URL is not set in backend/.env"
}
$url = ($line -split '=', 2)[1].Trim()

$ngrok = if ($env:NGROK_EXE) { $env:NGROK_EXE } else { "ngrok" }
& $ngrok http 8000 --url=$url --traffic-policy-file (Join-Path $PSScriptRoot "ngrok-voice-policy.yml")
