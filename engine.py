import re

try:
    from coreswap import CoreSwapManager, CoreSwapError
except ImportError:
    CoreSwapManager = None
    CoreSwapError = Exception


class PlayCodeError(Exception):
    """Custom error for PlayCode syntax, definition, or availability checks."""

    def __init__(self, message, line_no=None, fix_hint=None, error_kind="syntax"):
        msg_text = str(message or "").strip()
        self.message = msg_text if msg_text else "Invalid PlayCode statement."
        self.line_no = line_no
        hint_text = str(fix_hint or "").strip()
        self.fix_hint = hint_text if hint_text else "Check the syntax on this line."
        if error_kind in ("syntax", "definition", "unavailable"):
            self.error_kind = error_kind
        else:
            self.error_kind = "syntax"
        super().__init__(self.format_message())

    def format_message(self):
        out = []
        if self.line_no is not None:
            out.append("Line %s: %s" % (str(self.line_no), self.message))
        else:
            out.append(self.message)
        if self.fix_hint:
            out.append("Fix: %s" % self.fix_hint)
        if self.error_kind == "definition":
            out.append("syntax: syntax error definition")
        elif self.error_kind == "unavailable":
            out.append("syntax: syntax not unavailable")
        else:
            out.append("syntax: syntax error")
        return "\n".join(out)


class _BlockResult:
    def __init__(self, lines, end_idx, trailing_else, start_line, end_line):
        self.lines = lines
        self.end_idx = end_idx
        self.trailing_else = trailing_else
        self.start_line = start_line
        self.end_line = end_line


class PlayCodeEngine:
    """Brython-compatible PlayCode engine with class & UI module hooks."""

    def __init__(self, asset_manager=None, button_manager=None, coreswap_manager=None):
        self.vars = {}
        self.locked_types = {}
        self.outputs = []
        self.events = []
        self.classes = {}
        self.engine_imported = False
        self.assets_imported = False
        self.button_imported = False
        self.asset_manager = asset_manager
        self.button_manager = button_manager
        self.coreswap_manager = coreswap_manager if coreswap_manager is not None else (
            CoreSwapManager() if CoreSwapManager else None
        )
        self._in_on_click = False
        self._source_lines = []
        self._block_spans = []

    def sync_coreswap_files(self, workspace_files=None, folder_files=None, on_swap=None):
        if self.coreswap_manager is None and CoreSwapManager is not None:
            self.coreswap_manager = CoreSwapManager(on_swap=on_swap)
        if self.coreswap_manager is not None:
            if on_swap is not None:
                self.coreswap_manager.on_swap = on_swap
            self.coreswap_manager.sync(workspace_files=workspace_files, folder_files=folder_files)

    def run_source(self, source):
        self.vars = {}
        self.locked_types = {}
        self.outputs = []
        self.events = []
        self.classes = {}
        self.engine_imported = False
        self.assets_imported = False
        self.button_imported = False
        self._in_on_click = False

        if self.button_manager is not None:
            self.button_manager.clear()

        text = str(source or "")
        lines = text.splitlines()
        self._source_lines = lines
        self._block_spans = self._collect_block_spans(lines)

        try:
            self._execute_block(lines, 0, len(lines), line_offset=1)
        except PlayCodeError as exc:
            err_line = exc.line_no
            matched_span = self._find_block_span(err_line)
            report = self.analyze_source(text, error_line=err_line, block_span=matched_span)
            merged_hint = self._merge_fix_hint(exc, report)
            raise PlayCodeError(
                exc.message,
                line_no=matched_span["label"] if (matched_span and "-" in str(err_line or "")) else err_line,
                fix_hint=merged_hint,
                error_kind=exc.error_kind,
            ) from exc

        return list(self.outputs)

    def run_button_click(self, button_name):
        if self.button_manager is None:
            return []
        btn = self.button_manager.buttons.get(str(button_name))
        if not btn or not btn.get("enabled", True):
            return []
        handlers = btn.get("handlers") or {}
        lines = handlers.get("on_click") or []
        if not lines:
            return []

        prev_outputs = list(self.outputs)
        self.outputs = []
        prev_in_click = self._in_on_click
        self._in_on_click = True
        try:
            self._execute_block(lines, 0, len(lines), line_offset=1)
            return list(self.outputs)
        finally:
            self._in_on_click = prev_in_click
            self.outputs = prev_outputs

    def _collect_block_spans(self, lines):
        spans = []
        stack = []
        for idx, raw in enumerate(lines, start=1):
            line = raw.strip()
            if re.match(r"^(when\s+.+|class\s+[A-Za-z_][A-Za-z0-9_]*(?:\s*:\s*[A-Za-z_][A-Za-z0-9_]*)?|on_click)\s*\{$", line):
                stack.append({"start": idx, "else_start": None, "depth": 1})
                continue

            if stack:
                top = stack[-1]
                if re.match(r"^\}\s*else\s*\{$", line) and top["depth"] == 1:
                    top["else_start"] = idx
                    continue
                if re.match(r"^else\s*\{$", line) and top["depth"] == 1:
                    top["else_start"] = idx
                    continue

                top["depth"] += line.count("{") - line.count("}")
                if top["depth"] <= 0:
                    opened = stack.pop()
                    spans.append({
                        "start": opened["start"],
                        "else_start": opened["else_start"],
                        "end": idx,
                        "label": "%d-%d" % (opened["start"], idx),
                    })
        return spans

    def _find_block_span(self, line_label):
        if not line_label:
            return None
        try:
            target = int(str(line_label).split("-")[0])
        except ValueError:
            return None
        candidates = [s for s in self._block_spans if s["start"] <= target <= s["end"]]
        if not candidates:
            return None
        return min(candidates, key=lambda s: s["end"] - s["start"])

    def _merge_fix_hint(self, exc, report):
        msg_low = (exc.message or "").lower()
        if "already " in msg_low or "type is locked" in msg_low or exc.error_kind == "unavailable":
            return exc.fix_hint

        findings = report.get("findings") or []
        if not findings:
            return exc.fix_hint

        target = None
        try:
            target = int(str(exc.line_no).split("-")[0])
        except (ValueError, TypeError):
            target = None

        same_line = [f for f in findings if target is not None and f["line"] == target]
        chosen = same_line[0] if same_line else findings[0]
        if chosen["fix"] and chosen["fix"] not in exc.fix_hint:
            return "%s (Line %d: %s)" % (chosen["fix"], chosen["line"], chosen["message"])
        return exc.fix_hint

    def analyze_source(self, source, error_line=None, block_span=None):
        lines = str(source or "").splitlines()
        spans = self._collect_block_spans(lines)
        active_span = block_span or self._find_block_span(error_line)

        findings = []
        defined_vars = set()
        imported = False
        has_button_import = False
        brace_depth = 0
        has_open_when = False

        for idx, raw in enumerate(lines, start=1):
            line = raw.strip()
            if not line or line.startswith("note:"):
                continue

            if re.match(r"^(from playcode import engine|import playcode(?:\.engine)?)$", line):
                imported = True
                continue
            if re.match(r"^from playcode import assets?$", line):
                continue
            if re.match(r"^from playcode import button$", line):
                has_button_import = True
                continue

            if not imported and idx == 1:
                findings.append({
                    "line": idx,
                    "kind": "syntax",
                    "message": "Library is not imported at the top of the file.",
                    "fix": 'Add "from playcode import engine" as the first code line.',
                })

            cls_btn = re.match(r"^class\s+([A-Za-z_][A-Za-z0-9_]*)\s*:\s*button\s*\{$", line)
            if cls_btn and not has_button_import:
                findings.append({
                    "line": idx,
                    "kind": "unavailable",
                    "message": "Class '%s' uses button without importing it." % cls_btn.group(1),
                    "fix": 'Add "from playcode import button" at the top of the file.',
                })

            if re.search(r"\bemit\s*:", line):
                findings.append({
                    "line": idx,
                    "kind": "syntax",
                    "message": 'Unexpected colon after "emit".',
                    "fix": 'Remove ":" after emit, e.g. emit "Hello".',
                })

            if re.search(r"\bto\s+tpe\s*=", line):
                findings.append({
                    "line": idx,
                    "kind": "syntax",
                    "message": 'Typo "tpe=" found in set statement.',
                    "fix": 'Replace "tpe=" with "type=".',
                })

            name_match = re.match(r"^name:\s*([A-Za-z_][A-Za-z0-9_]*)\s*=", line)
            if name_match:
                defined_vars.add(name_match.group(1))

            set_match = re.match(r"^set:\s*([A-Za-z_][A-Za-z0-9_]*)\s+match\s+to=", line)
            if set_match:
                defined_vars.add(set_match.group(1))

            if re.match(r"^when\s+.+\s*\{$", line):
                has_open_when = True

            if re.match(r"^else\s*\{$", line) and brace_depth == 0 and not has_open_when:
                findings.append({
                    "line": idx,
                    "kind": "syntax",
                    "message": 'Standalone "else {" has no matching "when ... {" block.',
                    "fix": 'Put a "when <condition> {" block before "else {", or remove the stray "else {".',
                })

            brace_depth += line.count("{") - line.count("}")
            if brace_depth < 0:
                findings.append({
                    "line": idx,
                    "kind": "syntax",
                    "message": 'Extra closing "}" without an opening "{".',
                    "fix": 'Remove the extra "}" or check the matching "when" / "else" / "class" block.',
                })
                brace_depth = 0
            elif brace_depth == 0:
                has_open_when = False

        if brace_depth > 0:
            last_span = spans[-1] if spans else None
            target_line = last_span["start"] if last_span else len(lines)
            findings.append({
                "line": target_line,
                "kind": "syntax",
                "message": "Unclosed block: missing %d closing '}'." % brace_depth,
                "fix": 'Close the open block with "}".',
            })

        block_context = None
        if active_span:
            s = max(1, active_span["start"])
            e = min(len(lines), active_span["end"])
            block_context = [{"line": n, "code": lines[n - 1]} for n in range(s, e + 1)]

        return {
            "imported": imported,
            "defined_vars": sorted(defined_vars),
            "block_span": active_span,
            "block_context": block_context,
            "error_line": error_line,
            "findings": findings,
        }
    def _line_label(self, start_line, end_line):
        if end_line is not None and end_line > start_line:
            return "%d-%d" % (start_line, end_line)
        return str(start_line)

    @staticmethod
    def _opposite_type(current_type):
        return "num" if current_type == "text" else "text"

    def _diagnose_type_request(self, var_name, requested_type, line_no):
        if var_name not in self.vars:
            return PlayCodeError(
                "Variable '%s' is not defined yet." % var_name,
                line_no=line_no,
                fix_hint='Define "%s" first, e.g. name: %s = "halo" or name: %s = 100.'
                % (var_name, var_name, var_name),
                error_kind="definition",
            )

        current_type = self.locked_types.get(var_name, self._detect_type(self.vars[var_name]))
        target_type = requested_type or self._opposite_type(current_type)
        suggested_other = self._opposite_type(current_type)

        if requested_type == current_type:
            msg = "Variable '%s' is already %s, so changing it to %s has no effect." % (
                var_name,
                current_type,
                requested_type,
            )
            hint = (
                'Variable "%s" is already %s. If you really want to change its type, '
                'switch to %s instead of %s.'
                % (var_name, current_type, suggested_other, requested_type)
            )
            return PlayCodeError(msg, line_no=line_no, fix_hint=hint, error_kind="definition")

        return PlayCodeError(
            "Cannot change '%s' from %s to %s because its type is locked."
            % (var_name, current_type, target_type),
            line_no=line_no,
            fix_hint='Keep "%s" as %s, or declare a new variable name for %s.'
            % (var_name, current_type, target_type),
            error_kind="definition",
        )

    def _smart_fix_for_line(self, raw_line, message, default_hint):
        text = str(raw_line or "").strip()
        msg_low = str(message or "").lower()
        if "already " in msg_low or "type is locked" in msg_low:
            return default_hint
        if re.match(r"^else\s*\{$", text):
            return 'Put a "when <condition> {" block before "else {", or remove the stray "else {".'
        if re.match(r"^emit\s*:", text):
            return 'Remove ":" after emit, e.g. emit "Hello".'
        if "to tpe=" in text or "tpe=" in msg_low:
            return 'Fix typo "tpe=" to "type=" (or use "set: out match to= a + b").'
        return default_hint

    def _wrap_error(self, exc, line_label, raw_line=""):
        kind = getattr(exc, "error_kind", "syntax")
        msg = getattr(exc, "message", None) or str(exc)
        default_hint = getattr(exc, "fix_hint", None) or "Check the syntax on this line."
        smart_hint = self._smart_fix_for_line(raw_line, msg, default_hint)
        return PlayCodeError(msg, line_no=line_label, fix_hint=smart_hint, error_kind=kind)

    def _execute_block(self, lines, start, end, line_offset=1, block_range_label=None):
        i = start
        while i < end:
            line_no = line_offset + i
            effective_label = str(line_no)
            raw = lines[i]
            line = raw.strip()

            if not line or line.startswith("note:"):
                i += 1
                continue

            if re.match(r"^(from playcode import engine|import playcode(?:\.engine)?)$", line):
                self.engine_imported = True
                i += 1
                continue

            if re.match(r"^from playcode import assets?$", line):
                self.assets_imported = True
                i += 1
                continue

            if re.match(r"^from playcode import button$", line):
                self.button_imported = True
                i += 1
                continue

            if not self.engine_imported:
                raise PlayCodeError(
                    "Library is not imported.",
                    line_no=effective_label,
                    fix_hint='Add "from playcode import engine" as the first code line.',
                    error_kind="syntax",
                )

            if re.match(r"^else\s*\{$", line):
                raise PlayCodeError(
                    'Standalone "else {" without a matching "when ... {" block.',
                    line_no=effective_label,
                    fix_hint='Put a "when <condition> {" block before "else {", or remove the stray "else {".',
                    error_kind="syntax",
                )

            load_match = re.match(r'^load\s+"([^"]+)"\s+as\s+([A-Za-z_][A-Za-z0-9_]*)$', line)
            if load_match:
                if not self.assets_imported:
                    raise PlayCodeError(
                        "Assets module is not imported.",
                        line_no=effective_label,
                        fix_hint='Add "from playcode import assets" before using load.',
                        error_kind="unavailable",
                    )
                path, alias = load_match.group(1), load_match.group(2)
                record = self.asset_manager.load(path, alias) if self.asset_manager else {"alias": alias, "path": path, "status": "ready"}
                self.vars[alias] = alias
                self.events.append({"type": "asset_load", "asset": record})
                i += 1
                continue

            status_match = re.match(r"^asset_status\s+([A-Za-z_][A-Za-z0-9_]*)$", line)
            if status_match:
                if not self.assets_imported:
                    raise PlayCodeError(
                        "Assets module is not imported.",
                        line_no=effective_label,
                        fix_hint='Add "from playcode import assets" before using asset_status.',
                        error_kind="unavailable",
                    )
                alias = status_match.group(1)
                status = self.asset_manager.status(alias) if self.asset_manager else "ready"
                self.outputs.append("%s:%s" % (alias, status))
                i += 1
                continue

            class_match = re.match(
                r"^class\s+([A-Za-z_][A-Za-z0-9_]*)(?:\s*:\s*([A-Za-z_][A-Za-z0-9_]*))?\s*\{$",
                line,
            )
            if class_match:
                cls_name = class_match.group(1)
                base_type = (class_match.group(2) or "").strip()
                if base_type == "button" and not self.button_imported:
                    raise PlayCodeError(
                        "Button module is not imported.",
                        line_no=effective_label,
                        fix_hint='Add "from playcode import button" at the top of the file.',
                        error_kind="unavailable",
                    )
                blk = self._extract_brace_block(lines, i, end, line_offset=line_offset)
                self._register_class(cls_name, base_type, blk.lines, line_offset + i + 1)
                i = blk.end_idx
                continue

            if line.startswith("set:"):
                self._handle_set(line[4:].strip(), effective_label)
                i += 1
                continue

            if line.startswith("name:"):
                body = line[len("name:") :].strip()
                if "=" not in body:
                    raise PlayCodeError(
                        "Invalid assignment format: %s" % line,
                        line_no=effective_label,
                        fix_hint='Use "name: hp = 100" or "name: title = \\"Hero\\"". ',
                        error_kind="syntax",
                    )
                var_name, expr = body.split("=", 1)
                var_name = var_name.strip()
                val = self._eval_expr(expr.strip(), effective_label)
                self.vars[var_name] = val
                if var_name not in self.locked_types:
                    self.locked_types[var_name] = self._detect_type(val)
                i += 1
                continue

            if line.startswith("emit "):
                val = self._eval_expr(line[5:].strip(), effective_label)
                self.outputs.append(self._format_value(val))
                i += 1
                continue

            when_match = re.match(r"^when\s+(.+?)\s*\{$", line)
            if when_match:
                if_res = self._extract_brace_block(lines, i, end, line_offset=line_offset)
                else_lines = []
                next_idx = if_res.end_idx
                else_start_line = line_offset + if_res.end_idx
                else_end_line = else_start_line

                if if_res.trailing_else:
                    else_res = self._extract_brace_block(lines, if_res.end_idx - 1, end, line_offset=line_offset)
                    else_lines = else_res.lines
                    next_idx = else_res.end_idx
                    else_start_line = else_res.start_line
                    else_end_line = else_res.end_line
                elif next_idx < end and re.match(r"^else\s*\{$", lines[next_idx].strip()):
                    else_res = self._extract_brace_block(lines, next_idx, end, line_offset=line_offset)
                    else_lines = else_res.lines
                    next_idx = else_res.end_idx
                    else_start_line = else_res.start_line
                    else_end_line = else_res.end_line

                cond = self._eval_condition(when_match.group(1).strip(), effective_label)
                chosen = if_res.lines if cond else else_lines
                chosen_offset = (line_offset + i + 1) if cond else (else_start_line + 1)
                self._execute_block(chosen, 0, len(chosen), line_offset=chosen_offset)
                i = next_idx
                continue

            if line.lower().startswith("coreswap"):
                if self.coreswap_manager is None:
                    raise PlayCodeError(
                        "CoreSwap module is not available.",
                        line_no=effective_label,
                        fix_hint="Make sure coreswap.py is present next to engine.py.",
                        error_kind="unavailable",
                    )
                try:
                    payload = self.coreswap_manager.execute_line(line, line_no=line_no)
                except CoreSwapError as exc:
                    raise PlayCodeError(
                        exc.message,
                        line_no=exc.line_no,
                        fix_hint=exc.fix_hint,
                        error_kind=exc.error_kind,
                    ) from exc
                if payload is not None:
                    self.events.append({"type": "coreswap", "swap": payload})
                i += 1
                continue

            raise PlayCodeError(
                "Unrecognized command: %s" % line,
                line_no=effective_label,
                fix_hint=self._smart_fix_for_line(raw, "Unrecognized command", 'Start with "note:", "name:", "set:", "emit ", "class ", or "when ... {".'),
                error_kind="syntax",
            )

    def _register_class(self, cls_name, base_type, body_lines, body_start_line):
        props = {}
        handlers = {}
        idx = 0
        while idx < len(body_lines):
            trimmed = body_lines[idx].strip()
            if not trimmed or trimmed.startswith("note:"):
                idx += 1
                continue
            if re.match(r"^on_click\s*\{$", trimmed):
                if self._in_on_click:
                    raise PlayCodeError(
                        "Nested on_click inside on_click is not allowed.",
                        line_no=body_start_line + idx,
                        fix_hint="Remove the nested on_click block to avoid a paradox.",
                        error_kind="definition",
                    )
                sub = self._extract_brace_block(body_lines, idx, len(body_lines), line_offset=body_start_line)
                handlers["on_click"] = sub.lines
                idx = sub.end_idx
                continue
            if ":" in trimmed:
                k, v = trimmed.split(":", 1)
                props[k.strip()] = self._eval_expr(v.strip(), body_start_line + idx)
            idx += 1

        spec = {"name": cls_name, "base": base_type or "object", "props": props, "handlers": handlers}
        self.classes[cls_name] = spec
        if base_type == "button" and self.button_manager is not None:
            btn_record = self.button_manager.register(spec)
            self.events.append({"type": "button_register", "button": btn_record})

    def _detect_type(self, value):
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return "num"
        return "text"

    def _handle_set(self, body, line_no):
        typed_match = re.match(r'^([A-Za-z_][A-Za-z0-9_]*)\s+to\s+type=\s*(num|text)(?:\("([^"]*)"\))?$', body)
        if typed_match:
            raise self._diagnose_type_request(typed_match.group(1), typed_match.group(2), line_no)

        math_match = re.match(
            r"^([A-Za-z_][A-Za-z0-9_]*)\s+match\s+to=\s*([A-Za-z_][A-Za-z0-9_]*)\s*([+\-xX*/])\s*(.+)$",
            body.replace("×", "x").replace("÷", "/"),
        )
        if math_match:
            target_var, src_var, op = math_match.group(1), math_match.group(2), self._normalize_op(math_match.group(3))
            rhs = self._to_number(self._eval_expr(math_match.group(4).strip(), line_no), line_no)
            if src_var not in self.vars:
                raise PlayCodeError("Source variable is not defined: %s" % src_var, line_no=line_no, fix_hint='Define "%s" first.' % src_var, error_kind="definition")
            lhs = self._to_number(self.vars[src_var], line_no)
            if op == "+":
                res = lhs + rhs
            elif op == "-":
                res = lhs - rhs
            elif op == "*":
                res = lhs * rhs
            elif op == "/":
                if rhs == 0:
                    raise PlayCodeError("Division by zero.", line_no=line_no, fix_hint='Replace divisor with a non-zero number, e.g. "set: out match to= hp / 2".', error_kind="definition")
                res = lhs / rhs
            else:
                raise PlayCodeError("Unsupported operator: %s" % op, line_no=line_no, error_kind="syntax")
            self.vars[target_var] = self._clean_number(res)
            if target_var not in self.locked_types:
                self.locked_types[target_var] = "num"
            return

        raise PlayCodeError("Invalid set: format -> set: %s" % body, line_no=line_no, error_kind="syntax")

    @staticmethod
    def _normalize_op(op):
        if op in ("×", "x", "X"):
            return "*"
        if op == "÷":
            return "/"
        return op

    def _eval_expr(self, expr, line_no):
        trimmed = expr.strip()
        if not trimmed:
            return ""
        if trimmed.lower() == "true":
            return True
        if trimmed.lower() == "false":
            return False
        parts = self._split_top_level_plus(trimmed)
        if len(parts) > 1:
            vals = [self._eval_single(p.strip()) for p in parts]
            if any(isinstance(v, str) for v in vals):
                return "".join(self._format_value(v) for v in vals)
            return self._clean_number(sum(self._to_number(v, line_no) for v in vals))
        return self._eval_single(trimmed)

    def _eval_single(self, token):
        if token.startswith('"') and token.endswith('"') and len(token) >= 2:
            return token[1:-1]
        if token in self.vars:
            return self.vars[token]
        try:
            return self._clean_number(float(token))
        except ValueError:
            return token

    def _eval_condition(self, cond, line_no):
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s*(>=|<=|==|!=|>|<)\s*(.+)$", cond)
        if m:
            var_name, op, rhs_raw = m.group(1), m.group(2), m.group(3).strip()
            if var_name not in self.vars:
                raise PlayCodeError("Variable is not defined: %s" % var_name, line_no=line_no, fix_hint='Define "%s" before "when", e.g. "name: %s = 10".' % (var_name, var_name), error_kind="definition")
            lhs = self.vars[var_name]
            rhs = self._eval_expr(rhs_raw, line_no)
            if op == "==":
                return self._format_value(lhs) == self._format_value(rhs) if (isinstance(lhs, str) or isinstance(rhs, str)) else self._to_number(lhs, line_no) == self._to_number(rhs, line_no)
            if op == "!=":
                return self._format_value(lhs) != self._format_value(rhs) if (isinstance(lhs, str) or isinstance(rhs, str)) else self._to_number(lhs, line_no) != self._to_number(rhs, line_no)
            ln, rn = self._to_number(lhs, line_no), self._to_number(rhs, line_no)
            return {">=": ln >= rn, "<=": ln <= rn, ">": ln > rn, "<": ln < rn}[op]
        return bool(self._eval_expr(cond, line_no))

    @staticmethod
    def _to_number(val, line_no):
        if isinstance(val, bool):
            return 1.0 if val else 0.0
        if isinstance(val, (int, float)):
            return float(val)
        try:
            return float(str(val).strip())
        except ValueError as exc:
            raise PlayCodeError("Value cannot be converted to num: %r" % (val,), line_no=line_no, error_kind="definition") from exc

    @staticmethod
    def _clean_number(num):
        return int(num) if float(num).is_integer() else num

    @staticmethod
    def _format_value(val):
        if isinstance(val, float) and val.is_integer():
            return str(int(val))
        return str(val)

    @staticmethod
    def _split_top_level_plus(expr):
        parts, in_q, start = [], False, 0
        for idx, ch in enumerate(expr):
            if ch == '"':
                in_q = not in_q
            elif ch == "+" and not in_q:
                parts.append(expr[start:idx])
                start = idx + 1
        parts.append(expr[start:])
        return parts

    @staticmethod
    def _extract_brace_block(lines, start_idx, end, line_offset=1):
        block, depth, i, trailing_else = [], 0, start_idx, False
        start_line = line_offset + start_idx
        end_line = start_line
        while i < end:
            raw = lines[i]
            trimmed = raw.strip()
            end_line = line_offset + i
            if i == start_idx:
                depth += trimmed.count("{") - trimmed.count("}")
                i += 1
                if depth == 0:
                    break
                continue
            if re.match(r"^\}\s*else\s*\{$", trimmed) and depth == 1:
                trailing_else = True
                i += 1
                break
            if trimmed == "}" and depth == 1:
                i += 1
                break
            depth += trimmed.count("{") - trimmed.count("}")
            block.append(raw)
            i += 1
        return _BlockResult(block, i, trailing_else, start_line, end_line)
