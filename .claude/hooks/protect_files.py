"""PreToolUse hook: block edits to secrets and lockfiles.

Reads the hook JSON from stdin. Exit 2 + stderr message blocks the tool call and
tells Claude why. Set CLAUDE_ALLOW_PROTECTED=1 to intentionally edit a lockfile.
"""
import fnmatch
import json
import os
import sys

SECRET_PATTERNS = [".env", ".env.*", "*.pem", "*.key", "*.p12", "*.pfx", "id_rsa*"]
SECRET_DIRS = {"secrets", ".secrets"}
LOCKFILES = ["package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "uv.lock"]
ALLOWED = {".env.example"}


def main() -> int:
    try:
        data = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0
    path = (data.get("tool_input") or {}).get("file_path") or ""
    if not path:
        return 0
    norm = path.replace("\\", "/")
    name = norm.rsplit("/", 1)[-1]
    parts = set(norm.lower().split("/"))

    if name in ALLOWED:
        return 0
    if any(fnmatch.fnmatch(name, p) for p in SECRET_PATTERNS) or parts & SECRET_DIRS:
        print(f"Blocked: {path} looks like a secret file. Edit .env.example instead; "
              "real secrets live in the secret manager.", file=sys.stderr)
        return 2
    if name in LOCKFILES and os.getenv("CLAUDE_ALLOW_PROTECTED") != "1":
        print(f"Blocked: {name} is a lockfile. Change the manifest and run the package manager "
              "instead (or set CLAUDE_ALLOW_PROTECTED=1 if intended).", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
