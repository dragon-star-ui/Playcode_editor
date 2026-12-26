class ButtonManager:
    def __init__(self):
        self.buttons = {}

    def register_button(self, name, props=None):
        key = str(name)
        p = dict(props or {})
        existing = self.buttons.get(key, {})
        skin_val = p.get("skin", p.get("asset_alias", existing.get("skin", "")))
        self.buttons[key] = {
            "x": float(p.get("x", existing.get("x", 0))),
            "y": float(p.get("y", existing.get("y", 0))),
            "w": float(p.get("w", existing.get("w", 120))),
            "h": float(p.get("h", existing.get("h", 40))),
            "pad_x": float(p.get("pad_x", existing.get("pad_x", 0))),
            "pad_y": float(p.get("pad_y", existing.get("pad_y", 0))),
            "fit": str(p.get("fit", existing.get("fit", "contain"))),
            "enabled": bool(p.get("enabled", existing.get("enabled", True))),
            "skin": str(skin_val or ""),
            "asset_alias": str(p.get("asset_alias", skin_val or "")),
            "label": str(p.get("label", existing.get("label", key))),
            "on_click": p.get("on_click", existing.get("on_click")),
        }

    def set_prop(self, name, prop, value):
        key = str(name)
        if key not in self.buttons:
            self.register_button(key, {})
        btn = self.buttons[key]
        if prop in ("x", "y", "w", "h", "pad_x", "pad_y"):
            btn[prop] = float(value)
        elif prop == "enabled":
            btn["enabled"] = bool(value)
        elif prop in ("skin", "asset_alias"):
            val = str(value or "")
            btn["skin"] = val
            btn["asset_alias"] = val
        elif prop == "fit":
            mode = str(value or "contain").lower()
            btn["fit"] = mode if mode in ("contain", "cover", "stretch") else "contain"
        else:
            btn[str(prop)] = value

    def set_skin(self, name, asset_ref):
        self.set_prop(name, "skin", asset_ref)

    def set_bounds(self, name, x=None, y=None, w=None, h=None, pad_x=None, pad_y=None):
        key = str(name)
        if key not in self.buttons:
            self.register_button(key, {})
        btn = self.buttons[key]
        if x is not None:
            btn["x"] = float(x)
        if y is not None:
            btn["y"] = float(y)
        if w is not None:
            btn["w"] = float(w)
        if h is not None:
            btn["h"] = float(h)
        if pad_x is not None:
            btn["pad_x"] = float(pad_x)
        if pad_y is not None:
            btn["pad_y"] = float(pad_y)

    def trigger_click(self, name):
        btn = self.buttons.get(str(name))
        if not btn or not btn.get("enabled", True):
            return []
        cb = btn.get("on_click")
        if callable(cb):
            res = cb()
            return list(res) if isinstance(res, (list, tuple)) else ([res] if res is not None else [])
        return []
