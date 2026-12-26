class AssetManager:
    """Resolves project-relative asset paths, status, and dimensions."""

    def __init__(self, project_root="main", file_registry=None):
        self.project_root = project_root.strip("/") or "main"
        self.file_registry = file_registry or {}
        self.assets = {}

    def resolve_path(self, rel_path):
        clean = str(rel_path or "").lstrip("/")
        if clean.startswith(self.project_root + "/"):
            return clean
        return "%s/%s" % (self.project_root, clean)

    def load(self, rel_path, alias, width=0, height=0):
        resolved = self.resolve_path(rel_path)
        exists = resolved in self.file_registry or rel_path in self.file_registry
        record = {
            "alias": alias,
            "path": rel_path,
            "resolved_path": resolved,
            "status": "ready" if exists or not self.file_registry else "missing",
            "width": width,
            "height": height,
        }
        self.assets[alias] = record
        return record

    def set_dimensions(self, alias, width, height):
        if alias in self.assets:
            self.assets[alias]["width"] = width
            self.assets[alias]["height"] = height

    def status(self, alias):
        item = self.assets.get(alias)
        return item["status"] if item else "missing"

    def info(self, alias):
        return self.assets.get(alias)
