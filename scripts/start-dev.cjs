const fs = require("node:fs");
const path = require("node:path");
const { spawn, spawnSync } = require("node:child_process");

const root = path.resolve(__dirname, "..");
const backendDir = path.join(root, "backend");
const frontendDir = path.join(root, "frontend");
const pythonPath = "C:\\Users\\Administrator\\AppData\\Local\\Programs\\Python\\Python312\\python.exe";
const nodePath = process.execPath;
const vitePath = path.join(frontendDir, "node_modules", "vite", "bin", "vite.js");
const backendRunner = path.join(__dirname, "run-backend-dev.py");

function openLog(filePath) {
  fs.mkdirSync(path.dirname(filePath), { recursive: true });
  return fs.openSync(filePath, "w");
}

function requireFile(filePath, label) {
  if (!fs.existsSync(filePath)) {
    throw new Error(`${label} was not found: ${filePath}`);
  }
}

function stopPortListeners(ports) {
  const psCommand = `
    # The backend reload watcher does not own the port itself, so stop it by command line first.
    Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
      Where-Object { $_.CommandLine -like '*run-backend-dev.py*' } |
      ForEach-Object {
        $output = taskkill.exe /PID $_.ProcessId /T /F 2>&1
        if ($LASTEXITCODE -eq 0) {
          Write-Output "Stopped backend reload watcher PID $($_.ProcessId)"
        } else {
          Write-Output "Could not stop backend reload watcher PID $($_.ProcessId): $output"
        }
      }

    $ports = @(${ports.join(",")})
    foreach ($port in $ports) {
      Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue |
        Select-Object -ExpandProperty OwningProcess -Unique |
        ForEach-Object {
          try {
            Stop-Process -Id $_ -Force -ErrorAction Stop
            Write-Output "Stopped PID $_ on port \${port}"
          } catch {
            Write-Output "Could not stop PID $_ on port \${port}: $($_.Exception.Message)"
          }
        }
    }
  `;

  const result = spawnSync(
    "powershell.exe",
    ["-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", psCommand],
    { cwd: root, encoding: "utf8", windowsHide: true },
  );

  if (result.stdout.trim()) {
    console.log(result.stdout.trim());
  }
  if (result.stderr.trim()) {
    console.warn(result.stderr.trim());
  }
}

function startService({ name, command, args, cwd, outPath, errPath, shell = false }) {
  const out = openLog(outPath);
  const err = openLog(errPath);
  const child = spawn(command, args, {
    cwd,
    detached: true,
    shell,
    windowsHide: true,
    stdio: ["ignore", out, err],
  });

  child.unref();
  return { name, pid: child.pid, url: name === "backend" ? "http://127.0.0.1:8000" : "http://127.0.0.1:5173" };
}

stopPortListeners([8000, 5173]);
requireFile(pythonPath, "Python");
requireFile(nodePath, "Node.js");
requireFile(vitePath, "Vite");

const services = [
  startService({
    name: "backend",
    command: pythonPath,
    // Runs uvicorn with auto-reload on changes under backend/app, see run-backend-dev.py
    args: [backendRunner],
    cwd: backendDir,
    outPath: path.join(backendDir, "backend.codex.out.log"),
    errPath: path.join(backendDir, "backend.codex.err.log"),
  }),
  startService({
    name: "frontend",
    command: nodePath,
    args: [vitePath, "--host", "127.0.0.1", "--port", "5173"],
    cwd: frontendDir,
    outPath: path.join(frontendDir, "frontend.codex.out.log"),
    errPath: path.join(frontendDir, "frontend.codex.err.log"),
  }),
];

console.log("Started dev services:");
for (const service of services) {
  console.log(`- ${service.name}: pid ${service.pid}, ${service.url}`);
}
console.log("Logs:");
console.log("- backend: backend/backend.codex.out.log, backend/backend.codex.err.log");
console.log("- frontend: frontend/frontend.codex.out.log, frontend/frontend.codex.err.log");
