#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["rdflib"]
# ///
"""
Rename a term of a Turtle file: every place the file writes it, its rdfs:label, and every
citation of it in the given files (a qname or a ttl://file.ttl/prefix:Name reference).

Usage:
  rename.py <file.ttl> <old> <new> [--label TEXT] [--cite PATH ...] [--dry-run]

  <old>, <new>   qnames of one prefix, e.g. ex:DecisionRefundFirst ex:RefundOrder
  --label TEXT   the new rdfs:label; the term must have exactly one
  --cite PATH    a file or a directory whose text files cite the term; a directory is
                 walked, without .git and the TTL file itself. Repeatable.
  --dry-run      print what would change, write nothing

The TTL is the root of an owl:imports closure: the rename covers the root and every local
file it imports, transitively, and --cite never rewrites one of them twice. The new name must
not be written in any file of the closure. After the write the closure is parsed again; a
failed parse restores every file the rename changed. The output lists each changed file with its count, then
the other terms whose statements name the term: their lines changed, so a check run with
--changed-since reads them next.

Exit 1 on an unknown old term, a new name in use, a label count other than one, or a parse
failure.
"""

import argparse
import re
import sys
from pathlib import Path

import rdflib

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).parent))
import locate  # noqa: E402


def token(qname: str) -> re.Pattern:
    """The qname as a whole token: not part of a longer name or of another prefix."""
    return re.compile(rf"(?<![\w:]){re.escape(qname)}(?![\w-])")


def relabel(text: str, statement, label: str) -> str:
    lines = text.splitlines(keepends=True)
    block = "".join(lines[statement.start - 1 : statement.end])
    found = re.findall(r"rdfs:label\s+(\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*')", block)
    if len(found) != 1:
        sys.exit(f"Error: {statement.subject} has {len(found)} rdfs:label values, not one")
    quoted = label.replace("\\", "\\\\").replace('"', '\\"')
    block = block.replace(found[0], f'"{quoted}"', 1)
    return "".join(lines[: statement.start - 1]) + block + "".join(lines[statement.end :])


def cited_files(paths: list[str], closure_paths: set[Path]):
    for raw in paths:
        p = Path(raw)
        candidates = p.rglob("*") if p.is_dir() else [p]
        for f in candidates:
            if f.is_file() and ".git" not in f.parts and f.resolve() not in closure_paths:
                yield f


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file")
    ap.add_argument("old")
    ap.add_argument("new")
    ap.add_argument("--label")
    ap.add_argument("--cite", action="append", default=[])
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    ttl = Path(args.file)
    # Every file of the owl:imports closure of the TTL; one file when it imports none.
    g, files = locate.load(args.file)
    old_uri, new_uri = locate.expand(g, args.old), locate.expand(g, args.new)
    old_q, new_q = locate.qname(g, old_uri), locate.qname(g, new_uri)

    own = locate.index_of(g, files).get(old_uri)
    if not own:
        sys.exit(f"Error: {old_q} is not the subject of a statement in {ttl} or a file it imports")
    used = [f.path for f in files if token(new_q).search(f.text)]
    if used or (new_uri, None, None) in g or (None, None, new_uri) in g:
        sys.exit(f"Error: {new_q} is already written in {used[0] if used else ttl}")

    old_token, new_token = token(old_q), token(new_q)
    owner, statement = own[0]
    renamed = {}  # path -> (original, new text)
    changes = []
    for f in files:
        text = relabel(f.text, statement, args.label) if args.label is not None and f is owner else f.text
        new_text, count = old_token.subn(new_q, text)
        if f is files[0] or new_text != f.text:
            changes.append((f.path, count))
        if new_text != f.text:
            renamed[f.path] = (f.text, new_text)

    closure_paths = {f.path.resolve() for f in files}
    cites = []
    for f in cited_files(args.cite, closure_paths):
        try:
            body = f.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        new_body, n = old_token.subn(new_q, body)
        if n:
            cites.append((f, new_body))
            changes.append((f, n))

    namers = set()
    for _original, new_text in renamed.values():
        lines = new_text.splitlines(keepends=True)
        namers |= {
            s.subject
            for s in locate.scan(new_text)
            if not locate.is_directive(s)
            and not s.subject.startswith("[")
            and s.subject != new_q
            and new_token.search("".join(lines[s.start - 1 : s.end]))
        }

    for f, n in changes:
        print(f"{f}: {n}")
    if namers:
        print("named by: " + ", ".join(sorted(namers)))
    if args.dry_run:
        return

    for path, (_original, new_text) in renamed.items():
        path.write_text(new_text, encoding="utf-8")
    try:
        locate.closure.load(ttl)
    except locate.closure.ClosureError as e:
        for path, (original, _new_text) in renamed.items():
            path.write_text(original, encoding="utf-8")
        sys.exit(f"Error: the closure does not parse after the rename, restored: {e}")
    for f, body in cites:
        f.write_text(body, encoding="utf-8")


if __name__ == "__main__":
    main()
