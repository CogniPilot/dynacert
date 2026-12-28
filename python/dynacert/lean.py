"""Lean source emission helpers (rationals, matrices, identifiers)."""

from __future__ import annotations

import re
from fractions import Fraction

# Must match the identifier quoting in rumoca's lean-dae template (`ident` macro).
LEAN_KEYWORDS = {
    "at", "by", "do", "else", "end", "fun", "from", "have", "if", "in", "let", "match", "then",
    "show", "with", "where", "for", "theorem", "def", "structure", "namespace", "section",
    "open", "import", "instance", "class", "variable", "universe", "example", "abbrev",
    "deriving", "mut", "return", "try", "catch", "finally", "unless", "calc", "suffices",
    "obtain", "Type", "Prop", "Sort", "local", "private", "protected", "noncomputable",
    "partial", "unsafe", "macro", "syntax", "notation", "λ", "Π", "Σ", "∀", "∃",
}


def ident(name: str) -> str:
    """Quote a Modelica name the same way rumoca's lean-dae target does."""
    if (name in LEAN_KEYWORDS or re.search(r"[.\[\]' $(,\-]", name) or name[:1].isdigit()):
        return f"«{name}»"
    return name


def sanitize(name: str) -> str:
    """rumoca's `sanitize` filter for model names (namespace / file name)."""
    return "".join(c if (c.isalnum() or c == "_") else "_" for c in name if c != "]")


def q(x) -> str:
    """A rational literal, valid at any numeric type (`ℚ`, `ℝ`)."""
    x = Fraction(x)
    if x.denominator == 1:
        return str(x.numerator)
    return f"{x.numerator}/{x.denominator}"


def sympy_to_lean(expr, names: dict) -> str:
    """Render a sympy rational/polynomial expression as a Lean `ℝ` term.

    `names` maps sympy symbols to Lean terms (e.g. a parameter symbol to `p.c`).
    Only `+ * / ^`(natural), rationals and mapped symbols are supported.
    """
    import sympy as sp

    def go(e) -> str:
        if e.is_Rational:
            return f"({q(Fraction(int(e.p), int(e.q)))} : ℝ)"
        if e.is_Symbol:
            if e not in names:
                raise ValueError(f"unmapped symbol {e}")
            return names[e]
        if e.is_Add:
            return "(" + " + ".join(go(a) for a in e.args) + ")"
        if e.is_Mul:
            num, den = sp.fraction(e)
            if den != 1:
                return f"({go(num)} / {go(den)})"
            return "(" + " * ".join(go(a) for a in e.args) + ")"
        if e.is_Pow and e.exp.is_Integer:
            if e.exp > 0:
                return f"({go(e.base)} ^ {int(e.exp)})"
            return f"(1 / ({go(e.base)} ^ {int(-e.exp)}))"
        raise ValueError(f"cannot render {e} in Lean")

    return go(sp.sympify(expr))
