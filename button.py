class ButtonManager:
    def __init__(self):
        self.buttons = {}

    def clear(self):
        self.buttons.clear()

    def register(self, spec):
        spec_dict = dict(spec or {})
        name = str(spec_dict.get("name") or "button")
        props = dict(spec_dict.get("props") or {})
        handlers = dict(spec_dict.get("handlers") or {})

        skin_val = props.get("skin", props.get("asset_alias", ""))
        record = {
            "name": name,
            "base": str(spec_dict.get("base") or "button"),
            "x": float(props.get("x", 0)),
            "y": float(props.get("y", 0)),
            "w": float(props.get("w", 120)),
            "h": float(props.get("h", 40)),
            "pad_x": float(props.get("pad_x", 0)),
            "pad_y": float(props.get("pad_y", 0)),
            "fit": self._normalize_fit(props.get("fit", "contain")),
            "enabled": bool(props.get("enabled", True)),
            "skin": str(skin_val or ""),
            "asset_alias": str(props.get("asset_alias", skin_val or "")),
            "label": str(props.get("label", name)),
            "props": props,
            "handlers": handlers,
            "_in_click": False,
        }
        self.buttons[name] = record
        return record

    @staticmethod
    def _normalize_fit(mode):
        val = str(mode or "contain").lower()
        return val if val in ("contain", "cover", "stretch") else "contain"

    def register_button(self, name, props=None):
        key = str(name)
        p = dict(props or {})
        existing = self.buttons.get(key, {})
        skin_val = p.get("skin", p.get("asset_alias", existing.get("skin", "")))
        record = {
            "name": key,
            "base": str(existing.get("base", "button")),
            "x": float(p.get("x", existing.get("x", 0))),
            "y": float(p.get("y", existing.get("y", 0))),
            "w": float(p.get("w", existing.get("w", 120))),
            "h": float(p.get("h", existing.get("h", 40))),
            "pad_x": float(p.get("pad_x", existing.get("pad_x", 0))),
            "pad_y": float(p.get("pad_y", existing.get("pad_y", 0))),
            "fit": self._normalize_fit(p.get("fit", existing.get("fit", "contain"))),
            "enabled": bool(p.get("enabled", existing.get("enabled", True))),
            "skin": str(skin_val or ""),
            "asset_alias": str(p.get("asset_alias", skin_val or "")),
            "label": str(p.get("label", existing.get("label", key))),
            "props": p,
            "handlers": dict(existing.get("handlers") or {}),
            "on_click": p.get("on_click", existing.get("on_click")),
            "_in_click": bool(existing.get("_in_click", False)),
        }
        self.buttons[key] = record
        return record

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
            btn["fit"] = self._normalize_fit(value)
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
        key = str(name)
        btn = self.buttons.get(key)
        if not btn or not btn.get("enabled", True):
            return []
        if btn.get("_in_click"):
            return []
        cb = btn.get("on_click")
        if callable(cb):
            btn["_in_click"] = True
            try:
                res = cb()
                return list(res) if isinstance(res, (list, tuple)) else ([res] if res is not None else [])
            finally:
                btn["_in_click"] = False
        return []
