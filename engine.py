import re


class PlayCodeError(Exception):
    """Custom error for PlayCode syntax or definition checks."""

    def __init__(self, message, line_no=None, fix_hint=None, error_kind="syntax"):
        msg_text = str(message or "").strip()
        self.message = msg_text if msg_text else "Invalid PlayCode statement."
        self.line_no = line_no
        hint_text = str(fix_hint or "").strip()
        self.fix_hint = hint_text if hint_text else "Check the syntax on this line."
        self.error_kind = "definition" if error_kind == "definition" else "syntax"
        super().__init__(self.format_message())

    def format_message(self):
        out = []
        if self.line_no is not None:
            out.append("Line %d: %s" % (int(self.line_no), self.message))
        else:
            out.append(self.message)
        if self.fix_hint:
            out.append("Fix: %s" % self.fix_hint)
        if self.error_kind == "definition":
            out.append("syntax: syntax error definition")
        else:
            out.append("syntax: syntax error")
        return "\n".join(out)


class _BlockResult:
    def __init__(self, lines, end_idx, trailing_else):
        self.lines = lines
        self.end_idx = end_idx
        self.trailing_else = trailing_else


class PlayCodeEngine:
    """Brython-compatible PlayCode engine."""

    def __init__(self):
        self.vars = {}
        self.locked_types = {}
        self.outputs = []
        self.engine_imported = False

    def run_source(self, source):
        self.vars = {}
        self.locked_types = {}
        self.outputs = []
        self.engine_imported = False

        lines = str(source or "").splitlines()
        self._execute_block(lines, 0, len(lines), line_offset=1)
        return list(self.outputs)

    def _execute_block(self, lines, start, end, line_offset=1):
        i = start
        while i < end:
            line_no = line_offset + i
            raw = lines[i]
            line = raw.strip()

            if not line or line.startswith("note:"):
                i += 1
                continue

            if re.match(r"^(from playcode import engine|import playcode(?:\.engine)?)$", line):
                self.engine_imported = True
                i += 1
                continue

            if not self.engine_imported:
                raise PlayCodeError(
                    "Library is not imported.",
                    line_no=line_no,
                    fix_hint='Add "from playcode import engine" as the first code line.',
                    error_kind="syntax",
                )

            if line.startswith("set:"):
                self._handle_set(line[4:].strip(), line_no)
                i += 1
                continue

            if line.startswith("name:"):
                body = line[len("name:") :].strip()
                if "=" not in body:
                    raise PlayCodeError(
                        "Invalid assignment format: %s" % line,
                        line_no=line_no,
                        fix_hint='Use "name: hp = 100" for numbers or "name: title = \\"Hero\\"" for text.',
                        error_kind="syntax",
                    )
                var_name, expr = body.split("=", 1)
                var_name = var_name.strip()
                if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", var_name):
                    raise PlayCodeError(
                        "Invalid variable name: %s" % var_name,
                        line_no=line_no,
                        fix_hint='Remove spaces and symbols; use "name: player_hp = 100".',
                        error_kind="syntax",
                    )
                val = self._eval_expr(expr.strip(), line_no)
                self.vars[var_name] = val
                if var_name not in self.locked_types:
                    self.locked_types[var_name] = self._detect_type(val)
                i += 1
                continue

            if line.startswith("emit "):
                val = self._eval_expr(line[5:].strip(), line_no)
                self.outputs.append(self._format_value(val))
                i += 1
                continue

            when_match = re.match(r"^when\s+(.+?)\s*\{$", line)
            if when_match:
                cond = self._eval_condition(when_match.group(1).strip(), line_no)
                if_res = self._extract_brace_block(lines, i, end)
                else_lines = []
                next_idx = if_res.end_idx
                else_offset = line_offset + if_res.end_idx

                if if_res.trailing_else:
                    else_start = if_res.end_idx - 1
                    else_res = self._extract_brace_block(lines, else_start, end)
                    else_lines = else_res.lines
                    next_idx = else_res.end_idx
                    else_offset = line_offset + else_start + 1
                elif next_idx < end and re.match(r"^else\s*\{$", lines[next_idx].strip()):
                    else_start = next_idx
                    else_res = self._extract_brace_block(lines, else_start, end)
                    else_lines = else_res.lines
                    next_idx = else_res.end_idx
                    else_offset = line_offset + else_start + 1

                chosen = if_res.lines if cond else else_lines
                chosen_offset = (line_offset + i + 1) if cond else else_offset
                self._execute_block(chosen, 0, len(chosen), line_offset=chosen_offset)
                i = next_idx
                continue

            raise PlayCodeError(
                "Unrecognized command: %s" % line,
                line_no=line_no,
                fix_hint='Start the line with "note:", "name:", "set:", "emit ", or "when ... {".',
                error_kind="syntax",
            )

    def _detect_type(self, value):
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return "num"
        return "text"

    def _lock_fix_hint(self, var_name, locked_type):
        if locked_type == "num":
            return (
                'Remove "set: %s to type=..." and use "set: next_%s match to= %s + 10" '
                'for math or "name: %s = 150" to set a new number.'
                % (var_name, var_name, var_name, var_name)
            )
        return (
            'Remove "set: %s to type=..." and update it with "name: %s = \\"New text\\"".'
            % (var_name, var_name)
        )

    def _handle_set(self, body, line_no):
        typed_val_match = re.match(
            r'^([A-Za-z_][A-Za-z0-9_]*)\s+to\s+type=\s*(num|text)\("([^"]*)"\)$',
            body,
        )
        if typed_val_match:
            var_name = typed_val_match.group(1)
            if var_name not in self.vars:
                raise PlayCodeError(
                    "Variable is not defined: %s" % var_name,
                    line_no=line_no,
                    fix_hint='Define it first with "name: %s = 100" or "name: %s = \\"text\\"".'
                    % (var_name, var_name),
                    error_kind="definition",
                )
            locked = self.locked_types.get(var_name, self._detect_type(self.vars[var_name]))
            raise PlayCodeError(
                "Variable '%s' is already locked to type %s." % (var_name, locked),
                line_no=line_no,
                fix_hint=self._lock_fix_hint(var_name, locked),
                error_kind="definition",
            )

        type_match = re.match(
            r"^([A-Za-z_][A-Za-z0-9_]*)\s+to\s+type=\s*(num|text)$",
            body,
        )
        if type_match:
            var_name, target_type = type_match.group(1), type_match.group(2)
            if var_name not in self.vars:
                raise PlayCodeError(
                    "Variable is not defined: %s" % var_name,
                    line_no=line_no,
                    fix_hint='Define it first with "name: %s = 100" or "name: %s = \\"text\\"".'
                    % (var_name, var_name),
                    error_kind="definition",
                )
            locked = self.locked_types.get(var_name, self._detect_type(self.vars[var_name]))
            if locked == target_type:
                msg = "Variable '%s' is already locked to type %s." % (var_name, locked)
            else:
                msg = "Type change for '%s' from %s to %s is not allowed." % (
                    var_name,
                    locked,
                    target_type,
                )
            raise PlayCodeError(
                msg,
                line_no=line_no,
                fix_hint=self._lock_fix_hint(var_name, locked),
                error_kind="definition",
            )

        math_match = re.match(
            r"^([A-Za-z_][A-Za-z0-9_]*)\s+match\s+to=\s*([A-Za-z_][A-Za-z0-9_]*)\s*([+\-xX*/])\s*(.+)$",
            body.replace("×", "x").replace("÷", "/"),
        )
        if math_match:
            target_var = math_match.group(1)
            src_var = math_match.group(2)
            op = self._normalize_op(math_match.group(3))
            rhs = self._to_number(self._eval_expr(math_match.group(4).strip(), line_no), line_no)

            if src_var not in self.vars:
                raise PlayCodeError(
                    "Source variable is not defined: %s" % src_var,
                    line_no=line_no,
                    fix_hint='Define "%s" first with "name: %s = 10" before using "set:".'
                    % (src_var, src_var),
                    error_kind="definition",
                )
            lhs = self._to_number(self.vars[src_var], line_no)

            if op == "+":
                result = lhs + rhs
            elif op == "-":
                result = lhs - rhs
            elif op == "*":
                result = lhs * rhs
            elif op == "/":
                if rhs == 0:
                    raise PlayCodeError(
                        "Division by zero.",
                        line_no=line_no,
                        fix_hint='Replace the divisor with a non-zero number, e.g. "set: out match to= hp / 2".',
                        error_kind="definition",
                    )
                result = lhs / rhs
            else:
                raise PlayCodeError(
                    "Unsupported operator: %s" % op,
                    line_no=line_no,
                    fix_hint='Use +, -, *, or /, e.g. "set: total match to= hp * 2".',
                    error_kind="syntax",
                )

            cleaned = self._clean_number(result)
            self.vars[target_var] = cleaned
            if target_var not in self.locked_types:
                self.locked_types[target_var] = "num"
            return

        raise PlayCodeError(
            "Invalid set: format -> set: %s" % body,
            line_no=line_no,
            fix_hint='Use "set: total match to= hp + 25" (operators: +, -, *, /).',
            error_kind="syntax",
        )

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

        if (
            trimmed.startswith('"')
            and trimmed.endswith('"')
            and len(trimmed) >= 2
            and self._count_top_level_plus(trimmed) == 0
        ):
            return trimmed[1:-1]

        parts = self._split_top_level_plus(trimmed)
        if len(parts) > 1:
            evaluated = [self._eval_single(p.strip()) for p in parts]
            if any(isinstance(v, str) for v in evaluated):
                return "".join(self._format_value(v) for v in evaluated)
            total = sum(self._to_number(v, line_no) for v in evaluated)
            return self._clean_number(total)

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
        normalized = cond.replace("×", "*").replace("÷", "/")
        m = re.match(
            r"^([A-Za-z_][A-Za-z0-9_]*)\s*(>=|<=|==|!=|>|<)\s*(.+)$",
            normalized,
        )
        if m:
            var_name, op, rhs_raw = m.group(1), m.group(2), m.group(3).strip()
            if var_name not in self.vars:
                raise PlayCodeError(
                    "Variable is not defined: %s" % var_name,
                    line_no=line_no,
                    fix_hint='Define "%s" before "when", e.g. "name: %s = 10".'
                    % (var_name, var_name),
                    error_kind="definition",
                )
            lhs = self.vars[var_name]
            rhs = self._eval_expr(rhs_raw, line_no)

            if op == "==":
                if isinstance(lhs, str) or isinstance(rhs, str):
                    return self._format_value(lhs) == self._format_value(rhs)
                return self._to_number(lhs, line_no) == self._to_number(rhs, line_no)

            if op == "!=":
                if isinstance(lhs, str) or isinstance(rhs, str):
                    return self._format_value(lhs) != self._format_value(rhs)
                return self._to_number(lhs, line_no) != self._to_number(rhs, line_no)

            lhs_num = self._to_number(lhs, line_no)
            rhs_num = self._to_number(rhs, line_no)
            if op == ">=":
                return lhs_num >= rhs_num
            if op == "<=":
                return lhs_num <= rhs_num
            if op == ">":
                return lhs_num > rhs_num
            if op == "<":
                return lhs_num < rhs_num
        return bool(self._eval_expr(normalized, line_no))

    @staticmethod
    def _to_number(val, line_no):
        if isinstance(val, bool):
            return 1.0 if val else 0.0
        if isinstance(val, (int, float)):
            return float(val)
        try:
            return float(str(val).strip())
        except ValueError as exc:
            raise PlayCodeError(
                "Value cannot be converted to num: %r" % (val,),
                line_no=line_no,
                fix_hint='Use digits without quotes in "name:" or "set: match to=", e.g. 100.',
                error_kind="definition",
            ) from exc

    @staticmethod
    def _clean_number(num):
        if float(num).is_integer():
            return int(num)
        return num

    @staticmethod
    def _format_value(val):
        if isinstance(val, float) and val.is_integer():
            return str(int(val))
        return str(val)

    @staticmethod
    def _split_top_level_plus(expr):
        parts = []
        in_quotes = False
        start = 0
        for idx, ch in enumerate(expr):
            if ch == '"':
                in_quotes = not in_quotes
            elif ch == "+" and not in_quotes:
                parts.append(expr[start:idx])
                start = idx + 1
        parts.append(expr[start:])
        return parts

    def _count_top_level_plus(self, expr):
        return len(self._split_top_level_plus(expr)) - 1

    @staticmethod
    def _extract_brace_block(lines, start_idx, end):
        block = []
        depth = 0
        i = start_idx
        trailing_else = False

        while i < end:
            raw = lines[i]
            trimmed = raw.strip()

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

        return _BlockResult(block, i, trailing_else)
