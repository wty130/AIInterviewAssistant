$ErrorActionPreference = "Stop"

$nodeCandidates = @(
  "C:\nvm4w\nodejs\node.exe",
  "node.exe"
)

$node = $nodeCandidates | Where-Object {
  try {
    Get-Command $_ -ErrorAction Stop | Out-Null
    $true
  } catch {
    Test-Path $_
  }
} | Select-Object -First 1

if (-not $node) {
  throw "Node.js was not found. Expected C:\nvm4w\nodejs\node.exe or node.exe on PATH."
}

& $node "$PSScriptRoot\start-dev.cjs"
