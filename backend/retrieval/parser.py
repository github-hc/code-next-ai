import ast
import re
from pathlib import Path
from typing import List, Dict, Any


class ASTParser:
    """
    Parses Python source files using the built-in `ast` module and extracts:
      - Function / method / class definitions with their names, lines, code, docstring
      - File-level import statements (shared across all symbols in the file)
      - Function calls made inside each symbol's body
    """

    def __init__(self, log_ast_parser: bool = False):
        self.log_ast_parser = log_ast_parser

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def parse_file(self, file_path: Path | str) -> List[Dict[str, Any]]:
        """
        Parses a single Python file and returns a list of extracted symbols.

        Each symbol dict contains:
            name, type, start_line, end_line, docstring, code,
            imports (list[str]), function_calls (list[str])
        """
        file_path = Path(file_path)
        try:
            source = file_path.read_text(encoding="utf-8")
            tree = ast.parse(source, filename=str(file_path))
            if self.log_ast_parser:
                with open("tree_log.txt", "a", encoding="utf-8") as f:
                    f.write(f"=== AST Tree for {file_path} ===\n")
                    f.write(ast.dump(tree, indent=2) + "\n\n")
        except (SyntaxError, UnicodeDecodeError) as e:
            print(f"Warning: Failed to parse {file_path}. Error: {e}")
            return []

        # ── 1. Collect file-level imports once ─────────────────────────
        file_imports = self._extract_imports(tree)

        # ── 2. Walk the tree and collect symbols ────────────────────────
        symbols: List[Dict[str, Any]] = []

        class SymbolVisitor(ast.NodeVisitor):
            def visit_FunctionDef(self, node):
                self._extract(node, "function")
                self.generic_visit(node)

            def visit_AsyncFunctionDef(self, node):
                self._extract(node, "function")
                self.generic_visit(node)

            def visit_ClassDef(self, node):
                self._extract(node, "class")
                self.generic_visit(node)

            def _extract(self, node, symbol_type):
                docstring = ast.get_docstring(node)
                code_segment = ast.get_source_segment(source, node)
                if code_segment is None:
                    return

                calls = _extract_calls_from_node(node)

                symbols.append({
                    "name": node.name,
                    "type": symbol_type,
                    "start_line": node.lineno,
                    "end_line": node.end_lineno,
                    "docstring": docstring,
                    "code": code_segment,
                    "imports": file_imports,
                    "function_calls": calls,
                })

        SymbolVisitor().visit(tree)
        return symbols

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _extract_imports(tree: ast.AST) -> List[str]:
        """
        Returns human-readable import strings for every top-level import node.

        Examples:
            import os                    -> ["import os"]
            from pathlib import Path     -> ["from pathlib import Path"]
            from typing import List, Dict -> ["from typing import List, Dict"]
        """
        imports: List[str] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    s = f"import {alias.name}"
                    if alias.asname:
                        s += f" as {alias.asname}"
                    imports.append(s)
            elif isinstance(node, ast.ImportFrom):
                module = node.module or ""
                names = ", ".join(
                    (a.name + (f" as {a.asname}" if a.asname else ""))
                    for a in node.names
                )
                imports.append(f"from {module} import {names}")
        return imports


def _extract_calls_from_node(node: ast.AST) -> List[str]:
    """
    Walks an AST subtree and returns a deduplicated list of every function /
    method call found, e.g. ["print", "os.path.join", "self.clear"].
    """
    seen: set = set()
    calls: List[str] = []

    for child in ast.walk(node):
        if not isinstance(child, ast.Call):
            continue
        name = _call_name(child.func)
        if name and name not in seen:
            seen.add(name)
            calls.append(name)

    return calls


def _call_name(node: ast.expr) -> str:
    """Reconstructs a dotted call name from a Name or Attribute node."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        prefix = _call_name(node.value)
        return f"{prefix}.{node.attr}" if prefix else node.attr
    return ""


# ---------------------------------------------------------------------------
# Tree-sitter parser for JS / TS
# ---------------------------------------------------------------------------

class TreeSitterParser:
    """
    Parses JS/TS files using Tree-Sitter to extract functions, classes, and
    methods.  Also extracts function calls via a lightweight regex pass.
    """

    def __init__(self):
        try:
            from tree_sitter import Language, Parser
            import tree_sitter_javascript as tsjavascript
            import tree_sitter_typescript as tstypescript

            self.js_lang  = Language(tsjavascript.language())
            self.ts_lang  = Language(tstypescript.language_typescript())
            self.tsx_lang = Language(tstypescript.language_tsx())

            self.js_parser  = Parser(self.js_lang)
            self.ts_parser  = Parser(self.ts_lang)
            self.tsx_parser = Parser(self.tsx_lang)
            self.available  = True
        except ImportError as e:
            print(f"Tree-sitter not installed properly: {e}")
            self.available = False

    def parse_file(self, file_path: Path | str) -> List[Dict[str, Any]]:
        if not self.available:
            return []

        file_path = Path(file_path)
        try:
            source = file_path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            return []

        suffix = file_path.suffix.lower()
        if suffix in [".js", ".jsx"]:
            parser, lang = self.js_parser, self.js_lang
        elif suffix == ".ts":
            parser, lang = self.ts_parser, self.ts_lang
        elif suffix == ".tsx":
            parser, lang = self.tsx_parser, self.tsx_lang
        else:
            return []

        tree = parser.parse(bytes(source, "utf8"))

        # ── Extract file-level imports via regex (JS/TS) ───────────────
        file_imports = self._extract_js_imports(source)

        query_str = """
        (function_declaration) @function
        (method_definition) @method
        (class_declaration) @class
        (arrow_function) @arrow
        (lexical_declaration) @variable
        """

        from tree_sitter import Query, QueryCursor
        try:
            query  = Query(lang, query_str)
            cursor = QueryCursor(query)
            captures = cursor.captures(tree.root_node)
        except Exception as e:
            print(f"Warning: Failed to execute tree-sitter query on {file_path}. Error: {e}")
            return []

        symbols: List[Dict[str, Any]] = []

        # Track captured byte ranges so we can skip nodes fully nested inside
        # a larger already-captured node (avoids duplicate sub-arrow chunks).
        captured_ranges: List[tuple] = []   # list of (start_byte, end_byte)

        # ── Process non-arrow captures first so ranges are registered ──
        # Order: variable → function → method → class → arrow
        capture_order = ["variable", "function", "method", "class", "arrow"]
        ordered_captures = []
        for key in capture_order:
            if key in captures:
                ordered_captures.append((key, captures[key]))

        for capture_name, nodes in ordered_captures:
            for n in nodes:
                start_byte = n.start_byte
                end_byte   = n.end_byte
                start_line = n.start_point[0] + 1
                end_line   = n.end_point[0] + 1

                # ── Skip arrow functions fully nested inside a captured range ──
                if capture_name == "arrow":
                    is_nested = any(
                        s <= start_byte and end_byte <= e
                        for s, e in captured_ranges
                    )
                    if is_nested:
                        continue

                code_segment = source[start_byte:end_byte]
                if len(code_segment.strip()) < 5:
                    continue

                # ── Extract symbol name ────────────────────────────────
                if capture_name == "variable":
                    # For `const foo = ...` grab the declarator name
                    name = self._extract_variable_name(n, source)
                    if name is None:
                        continue          # skip simple primitives / no declarator
                    sym_type = "variable"
                else:
                    name_node = n.child_by_field_name("name")
                    name = (
                        source[name_node.start_byte:name_node.end_byte]
                        if name_node
                        else f"anonymous_{capture_name}"
                    )
                    sym_type = "class" if capture_name == "class" else "function"

                # Lightweight call extraction for JS/TS
                calls = self._extract_js_calls(code_segment)

                symbols.append({
                    "name":           name,
                    "type":           sym_type,
                    "start_line":     start_line,
                    "end_line":       end_line,
                    "docstring":      None,
                    "code":           code_segment,
                    "imports":        file_imports,
                    "function_calls": calls,
                })

                # Register this range so nested arrows are skipped
                captured_ranges.append((start_byte, end_byte))

        return symbols

    # ------------------------------------------------------------------
    # JS/TS helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _extract_variable_name(node, source: str):
        """
        Extracts the variable name from a `lexical_declaration` node
        (i.e. `const foo = ...` or `let bar = ...`).

        Returns the identifier name string, or None if:
          - no variable_declarator child exists, OR
          - the value is a simple primitive (string/number/boolean literal)
            that is not worth indexing as a standalone chunk.
        """
        # Find the first variable_declarator child
        declarator = None
        for child in node.children:
            if child.type == "variable_declarator":
                declarator = child
                break
        if declarator is None:
            return None

        # Get the identifier / pattern name
        name_node = declarator.child_by_field_name("name")
        if name_node is None:
            return None
        name = source[name_node.start_byte:name_node.end_byte]

        # Get the value node (rhs of the declaration)
        value_node = declarator.child_by_field_name("value")
        if value_node is None:
            return None

        # Skip trivial primitive declarations — only index complex values
        # (arrays, objects, arrow functions, template literals, calls, etc.)
        trivial_types = {
            "string", "number", "true", "false", "null", "undefined",
            "string_fragment",
        }
        if value_node.type in trivial_types:
            return None

        return name

    @staticmethod
    def _extract_js_imports(source: str) -> List[str]:
        """
        Extracts ES module import / require statements via regex.

        Handles:
            import React from 'react'
            import { useState, useEffect } from 'react'
            const x = require('module')
        """
        patterns = [
            r"^import\s+.+?from\s+['\"].+?['\"]",   # ES import
            r"^const\s+\S+\s*=\s*require\(['\"].+?['\"]\)",  # CommonJS
        ]
        imports: List[str] = []
        for line in source.splitlines():
            stripped = line.strip()
            for pat in patterns:
                if re.match(pat, stripped):
                    imports.append(stripped)
                    break
        return imports

    @staticmethod
    def _extract_js_calls(code: str) -> List[str]:
        """
        Lightweight regex-based function call extractor for JS/TS code.
        Matches patterns like: identifier(  or  obj.method(
        """
        raw = re.findall(r"([\w$][\w$.]*)(?:\s*)\(", code)
        # Filter out keywords that look like calls
        keywords = {"if", "for", "while", "switch", "catch", "function", "return"}
        seen: set = set()
        calls: List[str] = []
        for name in raw:
            if name not in keywords and name not in seen:
                seen.add(name)
                calls.append(name)
        return calls
