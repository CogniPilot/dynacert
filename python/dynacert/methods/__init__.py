"""Methods behind the contract (`contract.py`), ported from DynaCert 1 one at a time.

Importing this package registers every ported method; `portfolio()` lists them cheapest
first: lmi (10) < polyhedral (20) < switched (30) < sector (40) < compose (45). The search
code came from DynaCert 1 (`methods/search/`, docs/methods.md). Lean is emitted by
`dynacert.emit` for lmi, sector and compose; polyhedral and switched have no emitter yet.
"""

from .contract import REGISTRY, YES, Applies, Candidate, Method, portfolio, register
from . import lmi, polyhedral, switched, sector  # noqa: E402,F401  (registration)

__all__ = ["REGISTRY", "YES", "Applies", "Candidate", "Method", "portfolio", "register"]
