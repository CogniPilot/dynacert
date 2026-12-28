"""Where DynaCert 2's rumoca is (docs/rumoca-dynacert-v2.md).

DynaCert 2 uses a released rumoca, version `RUMOCA_VERSION` (the first with `Model.provenance()`
and `each = "function"` targets): its CLI and its Python binding. The code-generation targets
(`dynacert_sem`, `sympy_dae`, `lean_dae`) are DynaCert's own, in `rumoca-targets/` of this
repository. It never uses or changes DynaCert 1's installed binding (`~/.local`, rumoca 0.10.3).

`python -m dynacert.claim.rumoca_env install` puts the release into `<repo>/.rumoca/<version>/`:
the CLI as `rumoca` (from the GitHub release) and the binding under `py/` (from PyPI).

Environment (all optional):

* `DYNACERT_RUMOCA_HOME=<dir>`: a directory laid out like `.rumoca/<version>/` (`rumoca`, `py/`);
* `DYNACERT_RUMOCA` (CLI binary), `DYNACERT_TARGETS` (target directory, default
  `<repo>/rumoca-targets`) and `PYTHONPATH` (binding) override the parts separately, e.g. to
  try a development build of rumoca.

`ensure()` puts the binding first on `sys.path` (before anything imports `rumoca`), exports
`DYNACERT_RUMOCA`/`DYNACERT_TARGETS`, and checks all three; it raises
`RumocaMissing` saying what to do.
"""

from __future__ import annotations

import os
import platform
import subprocess
import sys
from pathlib import Path

#: The rumoca release DynaCert 2 is built and tested against.
RUMOCA_VERSION = "0.11.1"
RELEASES = "https://github.com/CogniPilot/rumoca/releases/download"


class RumocaMissing(RuntimeError):
    pass


HELP = ("run `python -m dynacert.claim.rumoca_env install` (or set DYNACERT_RUMOCA_HOME, or "
        "DYNACERT_RUMOCA and PYTHONPATH); see docs/rumoca-dynacert-v2.md")

_done = None


REPO = Path(__file__).resolve().parents[3]
#: Where `install` puts the pinned release.
HOME = REPO / ".rumoca" / RUMOCA_VERSION
#: DynaCert's own code-generation targets.
TARGETS = REPO / "rumoca-targets"


def home() -> Path:
    h = os.environ.get("DYNACERT_RUMOCA_HOME")
    return Path(h) if h else HOME


def paths() -> dict:
    h = home()
    return {
        "home": h,
        "bin": Path(os.environ["DYNACERT_RUMOCA"]) if os.environ.get("DYNACERT_RUMOCA")
        else h / "rumoca",
        "targets": Path(os.environ["DYNACERT_TARGETS"]) if os.environ.get("DYNACERT_TARGETS")
        else TARGETS,
        "python": h / "py",
    }


def ensure() -> dict:
    """Check and activate DynaCert 2's rumoca; returns the paths."""
    global _done
    if _done is not None:
        return _done
    p = paths()
    if p["python"].is_dir():
        old = sys.modules.get("rumoca")
        if old is not None and not str(old.__file__ or "").startswith(str(p["python"])):
            # DynaCert 1's binding was imported first (another module, a test): drop it, so
            # the import below loads DynaCert 2's (a different extension file)
            for name in [m for m in sys.modules if m == "rumoca" or m.startswith("rumoca.")]:
                del sys.modules[name]
        if str(p["python"]) not in sys.path:
            sys.path.insert(0, str(p["python"]))
    missing = []
    if not p["bin"].is_file():
        missing.append(f"the rumoca CLI ({p['bin']})")
    if not (p["targets"] / "dynacert_sem").is_dir():
        missing.append(f"the dynacert_sem target ({p['targets']})")
    try:
        import rumoca
        if not hasattr(rumoca.Model, "provenance"):
            missing.append(f"a rumoca binding with Model.provenance() (found {rumoca.__file__}; "
                           f"needs rumoca >= {RUMOCA_VERSION})")
    except ImportError:
        missing.append("the rumoca Python binding")
    if missing:
        raise RumocaMissing("DynaCert 2's rumoca is missing: " + "; ".join(missing) + ". " + HELP)
    os.environ["DYNACERT_RUMOCA"] = str(p["bin"])
    os.environ["DYNACERT_TARGETS"] = str(p["targets"])
    p["version"] = describe(p)
    _done = p
    return p


def binding():
    """The pinned rumoca Python module, after `ensure()` (never DynaCert 1's)."""
    ensure()
    import rumoca
    return rumoca


def describe(p: dict) -> str:
    """`rumoca <version> (<CLI path>)`."""
    try:
        v = subprocess.run([str(p["bin"]), "--version"], capture_output=True, text=True,
                           timeout=30).stdout.strip() or "rumoca"
    except OSError:
        v = "rumoca"
    return f"{v} ({p['bin']})"


def _cli_asset() -> str:
    system = {"Linux": "linux", "Darwin": "macos", "Windows": "windows"}.get(platform.system())
    machine = {"x86_64": "x86_64", "AMD64": "x86_64", "aarch64": "aarch64",
               "arm64": "aarch64"}.get(platform.machine())
    if system is None or machine is None:
        raise RumocaMissing(f"no rumoca {RUMOCA_VERSION} release CLI for "
                            f"{platform.system()} {platform.machine()}; set DYNACERT_RUMOCA")
    return f"rumoca-{system}-{machine}" + (".exe" if system == "windows" else "")


def install(dest: Path | None = None) -> Path:
    """Download the pinned release CLI and install its binding into `dest` (default `home()`)."""
    import urllib.request
    dest = Path(dest) if dest else home()
    dest.mkdir(parents=True, exist_ok=True)
    cli = dest / "rumoca"
    url = f"{RELEASES}/v{RUMOCA_VERSION}/{_cli_asset()}"
    print(f"downloading {url}")
    tmp = cli.with_suffix(".part")
    with urllib.request.urlopen(url) as r, open(tmp, "wb") as f:
        f.write(r.read())
    tmp.chmod(0o755)
    tmp.replace(cli)
    print(f"installing rumoca=={RUMOCA_VERSION} (Python binding) into {dest / 'py'}")
    subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--no-deps",
                    "--upgrade", "--target", str(dest / "py"), f"rumoca=={RUMOCA_VERSION}"],
                   check=True)
    out = subprocess.run([str(cli), "--version"], capture_output=True, text=True).stdout.strip()
    print(f"{out} in {dest}")
    return dest


if __name__ == "__main__":
    if sys.argv[1:] != ["install"]:
        sys.exit("usage: python -m dynacert.claim.rumoca_env install")
    install()
