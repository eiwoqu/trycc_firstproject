import os
import aiofiles
from pathlib import Path
from .base import BaseTool, ToolResult

# Allowed base directory (sandbox for file access)
WORKSPACE_DIR = os.environ.get("AGENT_WORKSPACE", str(Path.home() / "agent_workspace"))


def _safe_path(relative_path: str) -> Path | None:
    """Resolve path and ensure it stays within WORKSPACE_DIR."""
    base = Path(WORKSPACE_DIR).resolve()
    target = (base / relative_path).resolve()
    try:
        target.relative_to(base)  # raises ValueError if outside base
        return target
    except ValueError:
        return None


class FileAccessTool(BaseTool):
    name = "file_access"
    description = (
        "Read, write, list, and manage files in the agent workspace. "
        "Use this to read local files, save results, or create new files. "
        f"The workspace directory is: {WORKSPACE_DIR}"
    )
    parameters = {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["read", "write", "list", "delete", "mkdir"],
                "description": "Action to perform: read file, write file, list directory, delete file, or create directory",
            },
            "path": {
                "type": "string",
                "description": "Relative path within the workspace (e.g. 'notes.txt' or 'data/results.json')",
            },
            "content": {
                "type": "string",
                "description": "Content to write (required for 'write' action)",
            },
        },
        "required": ["action", "path"],
    }

    async def run(self, action: str, path: str, content: str = "") -> ToolResult:
        # Ensure workspace exists
        os.makedirs(WORKSPACE_DIR, exist_ok=True)

        safe = _safe_path(path)
        if safe is None:
            return ToolResult(success=False, output="", error="Path traversal detected. Access denied.")

        try:
            if action == "read":
                if not safe.exists():
                    return ToolResult(success=False, output="", error=f"File not found: {path}")
                if not safe.is_file():
                    return ToolResult(success=False, output="", error=f"Not a file: {path}")
                async with aiofiles.open(safe, "r", encoding="utf-8", errors="replace") as f:
                    text = await f.read()
                return ToolResult(success=True, output=f"Contents of {path}:\n\n{text}")

            elif action == "write":
                safe.parent.mkdir(parents=True, exist_ok=True)
                async with aiofiles.open(safe, "w", encoding="utf-8") as f:
                    await f.write(content)
                return ToolResult(success=True, output=f"Successfully wrote {len(content)} chars to {path}")

            elif action == "list":
                target = safe if safe.is_dir() else safe.parent
                if not target.exists():
                    return ToolResult(success=False, output="", error=f"Directory not found: {path}")
                items = []
                for item in sorted(target.iterdir()):
                    rel = item.relative_to(Path(WORKSPACE_DIR))
                    kind = "DIR" if item.is_dir() else f"{item.stat().st_size}B"
                    items.append(f"  [{kind}] {rel}")
                output = f"Contents of {target.relative_to(Path(WORKSPACE_DIR)) or '.'}:\n" + "\n".join(items)
                return ToolResult(success=True, output=output or "Empty directory.")

            elif action == "delete":
                if not safe.exists():
                    return ToolResult(success=False, output="", error=f"Not found: {path}")
                if safe.is_dir():
                    import shutil
                    shutil.rmtree(safe)
                else:
                    safe.unlink()
                return ToolResult(success=True, output=f"Deleted: {path}")

            elif action == "mkdir":
                safe.mkdir(parents=True, exist_ok=True)
                return ToolResult(success=True, output=f"Created directory: {path}")

            else:
                return ToolResult(success=False, output="", error=f"Unknown action: {action}")

        except Exception as e:
            return ToolResult(success=False, output="", error=str(e))
