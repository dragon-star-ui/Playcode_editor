class ButtonManager:
    """Stores UI button class definitions (Sketchware Y-up coordinates)."""

    def __init__(self):
        self.buttons = {}

    def clear(self):
        self.buttons.clear()

    def register(self, class_spec):
        props = dict(class_spec.get("props") or {})
        record = {
            "name": class_spec["name"],
            "skin": props.get("skin", ""),
            "hover_skin": props.get("hover_skin", ""),
            "x": float(props.get("x", 0)),
            "y": float(props.get("y", 0)),
            "w": float(props.get("w", 120)),
            "h": float(props.get("h", 44)),
            "enabled": bool(props.get("enabled", True)),
            "handlers": dict(class_spec.get("handlers") or {}),
        }
        self.buttons[record["name"]] = record
        return record

    def get(self, name):
        return self.buttons.get(name)
