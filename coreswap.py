import re

_WORKSPACE_RE = re.compile(r"^\s*coreswap\s*:\s*([^\s(]+(?:\s+[^\s(]+)*)\s*$", re.I)
_FOLDER_RE = re.compile(r"^\s*coreswap\s*:\s*open_folder\s*\(\s*([^)]+?)\s*\)\s*$", re.I)


class CoreSwapError(Exception):
    def __init__(self, line_no, message, fix_hint, error_kind="definition"):
        super().__init__(message)
        self.error_kind = error_kind
        self.line_no = line_no
        self.message = message
        self.fix_hint = fix_hint


class CoreSwapManager:
    def __init__(self, workspace_files=None, folder_files=None, on_swap=None):
        self.workspace_files = dict(workspace_files or {})
        self.folder_files = dict(folder_files or {})
        self.on_swap = on_swap
        self.last_swap = None

    def sync(self, workspace_files=None, folder_files=None):
        if workspace_files is not None:
            self.workspace_files = dict(workspace_files)
        if folder_files is not None:
            self.folder_files = dict(folder_files)

    def _normalize_target(self, raw_target, default_ext=".playcode"):
        cleaned = str(raw_target or "").strip().strip('"').strip("'")
        if not cleaned:
            return ""
        if "." not in cleaned.split("/")[-1]:
            cleaned = cleaned + default_ext
        return cleaned

    def parse_line(self, line, line_no=1):
        raw = str(line or "").strip()
        if not raw or raw.startswith("note:"):
            return None
        if not raw.lower().startswith("coreswap"):
            return None

        m_folder = _FOLDER_RE.match(raw)
        if m_folder:
            target = self._normalize_target(m_folder.group(1))
            if not target:
                raise CoreSwapError(
                    line_no,
                    "Missing file name in open_folder().",
                    "Use coreswap: open_folder(scene2.playcode).",
                    error_kind="syntax",
                )
            return {
                "source": "folder",
                "target": target,
                "line_no": line_no,
            }

        m_ws = _WORKSPACE_RE.match(raw)
        if m_ws:
            target = self._normalize_target(m_ws.group(1))
            return {
                "source": "workspace",
                "target": target,
                "line_no": line_no,
            }

        raise CoreSwapError(
            line_no,
            "Invalid coreswap syntax.",
            "Use 'coreswap: file.playcode' or 'coreswap: open_folder(file.playcode)'.",
            error_kind="syntax",
        )

    def execute_line(self, line, line_no=1):
        cmd = self.parse_line(line, line_no=line_no)
        if cmd is None:
            return None

        target = cmd["target"]
        if cmd["source"] == "folder":
            if target not in self.folder_files:
                raise CoreSwapError(
                    line_no,
                    f"Folder file '{target}' not found.",
                    "Check the active Folder Workspace tab or upload the file first.",
                    error_kind="definition",
                )
            content = self.folder_files[target]
        else:
            if target not in self.workspace_files:
                raise CoreSwapError(
                    line_no,
                    f"Workspace file '{target}' not found.",
                    "Create the file in the Files sidebar or use coreswap: open_folder(file).",
                    error_kind="definition",
                )
            content = self.workspace_files[target]

        payload = {
            "source": cmd["source"],
            "target": target,
            "content": content,
            "line_no": line_no,
        }
        self.last_swap = payload
        if callable(self.on_swap):
            self.on_swap(payload)
        return payload
