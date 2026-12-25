from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any


class PlayCodeError(Exception):
    """Error khusus untuk sintaks atau eksekusi PlayCode."""


@dataclass
class _BlockResult:
    lines: list[str]
    end_idx: int
    trailing_else: bool


class PlayCodeEngine:
    """Engine PlayCode versi Python untuk paket `playcode/`."""

    def __init__(self) -> None:
        self.vars: dict[str, Any] = {}
        self.outputs: list[str] = []
        self.engine_imported: bool = False

    def run_source(self, source: str) -> list[str]:
        self.vars = {}
        self.outputs = []
        self.engine_imported = False

        lines = source.splitlines()
        self._execute_block(lines, 0, len(lines))
        return list(self.outputs)

    def _execute_block(self, lines: list[str], start: int, end: int) -> None:
        i = start
        while i < end:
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
                    'Library belum di-import. Tambahkan "from playcode import engine" di atas.'
                )

            if line.startswith("set:"):
                self._handle_set(line[4:].strip())
                i += 1
                continue

            if line.startswith("name:") or line.startswith("change name:"):
                body = (
                    line[len("change name:") :]
                    if line.startswith("change name:")
                    else line[len("name:") :]
                ).strip()
                if "=" not in body:
                    raise PlayCodeError(f"Format assignment tidak valid: {line}")
                var_name, expr = body.split("=", 1)
                self.vars[var_name.strip()] = self._eval_expr(expr.strip())
                i += 1
                continue

            if line.startswith("emit "):
                val = self._eval_expr(line[5:].strip())
                self.outputs.append(self._format_value(val))
                i += 1
                continue

            when_match = re.match(r"^when\s+(.+?)\s*\{$", line)
            if when_match:
                cond = self._eval_condition(when_match.group(1).strip())
                if_res = self._extract_brace_block(lines, i, end)
                else_lines: list[str] = []
                next_idx = if_res.end_idx

                if if_res.trailing_else:
                    else_res = self._extract_brace_block(lines, if_res.end_idx - 1, end)
                    else_lines = else_res.lines
                    next_idx = else_res.end_idx
                elif next_idx < end and re.match(r"^else\s*\{$", lines[next_idx].strip()):
                    else_res = self._extract_brace_block(lines, next_idx, end)
                    else_lines = else_res.lines
                    next_idx = else_res.end_idx

                chosen = if_res.lines if cond else else_lines
                self._execute_block(chosen, 0, len(chosen))
                i = next_idx
                continue

            raise PlayCodeError(f"Perintah tidak dikenali: {line}")

    def _handle_set(self, body: str) -> None:
        # Pola 1: set: <var> to type= num|text
        type_match = re.match(
            r"^([A-Za-z_][A-Za-z0-9_]*)\s+to\s+type=\s*(num|text)$",
            body,
        )
        if type_match:
            var_name, target_type = type_match.group(1), type_match.group(2)
            if var_name not in self.vars:
                raise PlayCodeError(f"Variabel belum ada: {var_name}")
            current = self.vars[var_name]
            if target_type == "num":
                self.vars[var_name] = self._to_number(current)
            else:
                self.vars[var_name] = self._format_value(current)
            return

        # Pola 2: set: <target> match to= <src> <op> <value>
        math_match = re.match(
            r"^([A-Za-z_][A-Za-z0-9_]*)\s+match\s+to=\s*([A-Za-z_][A-Za-z0-9_]*)\s*([+\-×÷*/])\s*(.+)$",
            body,
        )
        if math_match:
            target_var = math_match.group(1)
            src_var = math_match.group(2)
            op = self._normalize_op(math_match.group(3))
            rhs = self._to_number(self._eval_expr(math_match.group(4).strip()))

            if src_var not in self.vars:
                raise PlayCodeError(f"Variabel sumber belum ada: {src_var}")
            lhs = self._to_number(self.vars[src_var])

            if op == "+":
                result = lhs + rhs
            elif op == "-":
                result = lhs - rhs
            elif op == "*":
                result = lhs * rhs
            elif op == "/":
                if rhs == 0:
                    raise PlayCodeError("Pembagian dengan nol.")
                result = lhs / rhs
            else:
                raise PlayCodeError(f"Operator tidak didukung: {op}")

            self.vars[target_var] = self._clean_number(result)
            return

        raise PlayCodeError(f"Format set: tidak valid -> set: {body}")

    @staticmethod
    def _normalize_op(op: str) -> str:
        if op == "×":
            return "*"
        if op == "÷":
            return "/"
        return op

    def _eval_expr(self, expr: str) -> Any:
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
            total = sum(self._to_number(v) for v in evaluated)
            return self._clean_number(total)

        return self._eval_single(trimmed)

    def _eval_single(self, token: str) -> Any:
        if token.startswith('"') and token.endswith('"') and len(token) >= 2:
            return token[1:-1]
        if token in self.vars:
            return self.vars[token]
        try:
            return self._clean_number(float(token))
        except ValueError:
            return token

    def _eval_condition(self, cond: str) -> bool:
        normalized = (
            cond.replace("×", "*")
            .replace("÷", "/")
            .replace(" and ", " and ")
            .replace(" or ", " or ")
        )
        m = re.match(
            r"^([A-Za-z_][A-Za-z0-9_]*)\s*(>=|<=|==|!=|>|<)\s*(.+)$",
            normalized,
        )
        if m:
            var_name, op, rhs_raw = m.group(1), m.group(2), m.group(3).strip()
            if var_name not in self.vars:
                raise PlayCodeError(f"Variabel belum ada: {var_name}")
            lhs = self._to_number(self.vars[var_name])
            rhs = self._to_number(self._eval_expr(rhs_raw))
            ops = {
                ">=": lhs >= rhs,
                "<=": lhs <= rhs,
                "==": lhs == rhs,
                "!=": lhs != rhs,
                ">": lhs > rhs,
                "<": lhs < rhs,
            }
            return ops[op]
        return bool(self._eval_expr(normalized))

    @staticmethod
    def _to_number(val: Any) -> float:
        if isinstance(val, bool):
            return 1.0 if val else 0.0
        if isinstance(val, (int, float)):
            return float(val)
        try:
            return float(str(val).strip())
        except ValueError as exc:
            raise PlayCodeError(f"Nilai tidak bisa dijadikan num: {val!r}") from exc

    @staticmethod
    def _clean_number(num: float) -> int | float:
        if num.is_integer():
            return int(num)
        return num

    @staticmethod
    def _format_value(val: Any) -> str:
        if isinstance(val, float) and val.is_integer():
            return str(int(val))
        return str(val)

    @staticmethod
    def _split_top_level_plus(expr: str) -> list[str]:
        parts: list[str] = []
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

    def _count_top_level_plus(self, expr: str) -> int:
        return len(self._split_top_level_plus(expr)) - 1

    @staticmethod
    def _extract_brace_block(lines: list[str], start_idx: int, end: int) -> _BlockResult:
        block: list[str] = []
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

        return _BlockResult(lines=block, end_idx=i, trailing_else=trailing_else)
