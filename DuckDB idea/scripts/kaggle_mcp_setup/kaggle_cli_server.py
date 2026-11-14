"""Local MCP server (stdio, no SDK dependency): runs the official Kaggle CLI on this PC.
Token comes from KAGGLE_API_TOKEN in the environment. Only the kaggle CLI can be run (no shell).
Working folders are restricted to KAGGLE_WORK_ROOT."""
import json, os, re, subprocess, sys
from pathlib import Path

ROOT = Path(os.environ.get("KAGGLE_WORK_ROOT", str(Path.home()))).resolve()
TOKEN = os.environ.get("KAGGLE_API_TOKEN", "")

def log(*a):
    print(*a, file=sys.stderr, flush=True)

def redact(text):
    if TOKEN:
        text = text.replace(TOKEN, "KGAT_***")
    return re.sub(r"KGAT_[A-Za-z0-9]+", "KGAT_***", text)

def run_kaggle(args, cwd="", timeout_seconds=1800):
    if not isinstance(args, list) or not all(isinstance(a, (str, int, float)) for a in args):
        return "args must be a list of strings", True
    workdir = (ROOT / cwd).resolve() if cwd else ROOT
    if workdir != ROOT and ROOT not in workdir.parents:
        return f"Refused: cwd must be inside {ROOT}", True
    if not workdir.is_dir():
        return f"Folder not found: {workdir}", True
    code = "import sys; from kaggle.cli import main; sys.argv=['kaggle']+sys.argv[1:]; main()"
    try:
        proc = subprocess.run([sys.executable, "-c", code, *map(str, args)], cwd=workdir,
                              capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=max(10, min(int(timeout_seconds), 3600)))
    except subprocess.TimeoutExpired:
        return f"Timed out after {timeout_seconds}s", True
    out = f"exit code: {proc.returncode}\n--- stdout ---\n{proc.stdout[-20000:]}\n--- stderr ---\n{proc.stderr[-8000:]}"
    return redact(out), proc.returncode != 0

TOOLS = [
    {"name": "kaggle",
     "description": ("Run the official Kaggle CLI on the user's PC. Examples: args=[\"datasets\",\"list\",\"--mine\"], "
                     "[\"datasets\",\"create\",\"-p\",\"<folder>\"], [\"kernels\",\"push\",\"-p\",\"<folder>\"], "
                     "[\"kernels\",\"status\",\"user/slug\"], [\"kernels\",\"output\",\"user/slug\",\"-p\",\"<folder>\"]. "
                     "cwd is relative to the project root and must stay inside it."),
     "inputSchema": {"type": "object", "properties": {
         "args": {"type": "array", "items": {"type": "string"}, "description": "Kaggle CLI arguments"},
         "cwd": {"type": "string", "description": "Working folder relative to the project root", "default": ""},
         "timeout_seconds": {"type": "integer", "default": 1800}},
         "required": ["args"]}},
    {"name": "info",
     "description": "Show the project root this server may use and whether a token is configured.",
     "inputSchema": {"type": "object", "properties": {}}},
]

def handle(msg):
    method, mid, params = msg.get("method"), msg.get("id"), msg.get("params") or {}
    if method == "initialize":
        return {"protocolVersion": params.get("protocolVersion", "2025-06-18"),
                "capabilities": {"tools": {}}, "serverInfo": {"name": "kaggle-cli", "version": "1.1.0"}}
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": TOOLS}
    if method == "tools/call":
        name, a = params.get("name"), params.get("arguments") or {}
        if name == "info":
            text, err = f"root: {ROOT}\ntoken configured: {bool(TOKEN)}\npython: {sys.executable}", False
        elif name == "kaggle":
            text, err = run_kaggle(a.get("args"), a.get("cwd", ""), a.get("timeout_seconds", 1800))
        else:
            raise KeyError(f"Unknown tool: {name}")
        return {"content": [{"type": "text", "text": text}], "isError": err}
    if method in ("resources/list",):
        return {"resources": []}
    if method in ("prompts/list",):
        return {"prompts": []}
    raise NotImplementedError(method)

def main():
    log(f"kaggle-cli server starting; root={ROOT}; token set={bool(TOKEN)}")
    stdin = open(sys.stdin.fileno(), "r", encoding="utf-8", newline="\n")
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        if "id" not in msg:          # notification
            continue
        try:
            reply = {"jsonrpc": "2.0", "id": msg["id"], "result": handle(msg)}
        except NotImplementedError as e:
            reply = {"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32601, "message": f"Method not found: {e}"}}
        except Exception as e:
            reply = {"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32603, "message": str(e)}}
        sys.stdout.write(json.dumps(reply) + "\n")
        sys.stdout.flush()

if __name__ == "__main__":
    main()
