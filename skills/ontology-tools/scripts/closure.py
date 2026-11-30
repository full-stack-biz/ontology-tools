"""
The imports closure of a Turtle file: the file and, transitively, every owl:imports target
that is a local file, parsed into one rdflib.Graph.

A relative import IRI (<payroc.ttl>) resolves against the location of the file that states
it; a file: IRI names a path. An import of another scheme (http, https) is not fetched: the
loader prints one note line for it on stderr. A missing local file and a parse error raise
ClosureError with the file's path (and the line, for a parse error).

Each file is parsed into the same graph, in the order the imports are found, so a single
file with no owl:imports gives the graph that rdflib.Graph().parse(file) gives.
"""

import sys
from pathlib import Path
from urllib.parse import unquote, urlparse

import rdflib
from rdflib import OWL


class ClosureError(Exception):
    pass


def _display(path: Path, root: Path) -> Path:
    """The path under the root's directory as root's own path writes it (docs/payroc.ttl for
    a root given as docs/domain.ttl), else the absolute path."""
    try:
        return root.parent / path.relative_to(root.resolve().parent)
    except ValueError:
        return path


def parse(g: rdflib.Graph, path: Path):
    """Parse the file into g; a failure raises ClosureError with the path and the line."""
    try:
        g.parse(path, format="turtle")
    except Exception as e:  # noqa: BLE001
        line = getattr(e, "lines", None)  # rdflib's BadSyntax: the 0-based line
        why = getattr(e, "_why", None) or str(e)
        where = f"{path}: line {line + 1}" if isinstance(line, int) else str(path)
        raise ClosureError(f"parse error in {where}: {why}") from e


def load(root) -> tuple[rdflib.Graph, list[Path]]:
    """(the merged graph, the files of the closure: the root first, then each import in the
    order it is found)."""
    root = Path(root)
    if not root.is_file():
        raise ClosureError(f"file not found: {root}")
    g = rdflib.Graph()
    files = [root]
    seen = {root.resolve()}
    known_imports = set()
    k = 0
    while k < len(files):
        current = files[k]
        parse(g, current)
        for target in sorted(set(g.objects(None, OWL.imports)) - known_imports, key=str):
            known_imports.add(target)
            url = urlparse(str(target))
            if url.scheme != "file":
                print(f"note: not fetched: <{target}> (imported in {current})", file=sys.stderr)
                continue
            path = Path(unquote(url.path)).resolve()
            if path in seen:
                continue
            if not path.is_file():
                raise ClosureError(f"imported file not found: {path} (<{target}>, imported in {current})")
            seen.add(path)
            files.append(_display(path, root))
        k += 1
    return g, files


def load_or_exit(root) -> tuple[rdflib.Graph, list[Path]]:
    try:
        return load(root)
    except ClosureError as e:
        sys.exit(f"Error: {e}")
