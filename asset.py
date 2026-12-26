class AssetManager:
    """Resolves project-relative asset paths, status, aliases, and dimensions."""

    def __init__(self, project_root="main", file_registry=None):
        self.project_root = str(project_root or "main").strip("/") or "main"
        self.file_registry = file_registry or {}
        self.assets = {}
        self.aliases = {}

    def resolve_path(self, rel_path):
        clean = str(rel_path or "").lstrip("/")
        if clean.startswith(self.project_root + "/"):
            return clean
        return "%s/%s" % (self.project_root, clean)

    def _find_in_registry(self, rel_path, file_registry=None):
        reg = file_registry if file_registry is not None else self.file_registry
        if not rel_path or not isinstance(reg, dict):
            return None
        resolved = self.resolve_path(rel_path)
        for key in (rel_path, resolved, str(rel_path).lstrip("/")):
            if key in reg:
                return key
        base = str(rel_path).split("/")[-1]
        for key in reg:
            if str(key).endswith("/" + base):
                return key
        return None

    def load(self, rel_path, alias, width=0, height=0):
        resolved = self.resolve_path(rel_path)
        matched_key = self._find_in_registry(rel_path)
        exists = matched_key is not None
        record = {
            "alias": alias,
            "path": rel_path,
            "resolved_path": matched_key or resolved,
            "status": "ready" if exists or not self.file_registry else "missing",
            "width": width,
            "height": height,
        }
        self.assets[alias] = record
        self.aliases[alias] = matched_key or rel_path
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

    def resolve_data_url(self, ref, file_registry=None):
        reg = file_registry if file_registry is not None else self.file_registry
        if not ref or not isinstance(reg, dict):
            return ""
        target = self.aliases.get(ref, ref)
        if ref in self.assets:
            rec = self.assets[ref]
            target = rec.get("resolved_path") or rec.get("path") or target
        for key in (target, ref, self.resolve_path(target)):
            val = reg.get(key)
            if isinstance(val, str) and val.startswith("data:image/"):
                return val
        base = str(target).split("/")[-1]
        for k, v in reg.items():
            if (k == target or str(k).endswith("/" + base)) and isinstance(v, str) and v.startswith("data:image/"):
                return v
        return ""
