#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["rdflib"]
# ///
"""
Edit the statements of a Turtle file in place. Comments, sections and layout stay as they are,
and an edit is written only when it changes exactly the triples it was asked to change.

Usage:
  edit.py add       <file.ttl> <term> <property> <object>     state one more object
  edit.py set       <file.ttl> <term> <property> <object> [--old OBJECT]
                                                              replace the one object, or OBJECT
  edit.py remove    <file.ttl> <term> <property> [<object>]   remove one object, or all of them
  edit.py insert    <file.ttl> <where>          < block.ttl   add new terms or axioms
  edit.py replace   <file.ttl> <target>         < block.ttl   rewrite one statement
  edit.py delete    <file.ttl> <target>                       remove a term nothing refers to
  edit.py move      <file.ttl> <target> <where>               move it, with its comment lines
  edit.py deprecate <file.ttl> <term> [--by TERM]             owl:deprecated, dcterms:isReplacedBy

  <object>  Turtle, as the file writes it: ex:Root, 'true', '"a label"@en',
            '[ a owl:Restriction ; owl:onProperty ex:p ; owl:cardinality 1 ]'.
            With --text it is plain text, written as a string. '-' reads it from stdin.
  <target>  a term, or FILE.ttl:LINE for the one statement on that line, which is how an
            anonymous axiom ([ a owl:AllDisjointClasses ; ... ] .) is named
  <where>   --after TARGET, --section PART-OF-TITLE and/or --file FILE

  --dry-run prints the triples and a text diff, and writes nothing.

The file is the root of an owl:imports closure; a term is found in whichever file states it.
Before the write, the edited text is parsed and its triples are compared with the triples
before the edit, less those removed, plus those added. Any other difference is an error.
Exit 1, with nothing written, on an error.
"""

import argparse
import difflib
import re
import sys
from collections import Counter
from pathlib import Path

import rdflib
from rdflib import OWL, RDF, BNode, URIRef
from rdflib.namespace import DCTERMS

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import locate  # noqa: E402
from rename import token  # noqa: E402

TOKEN = re.compile(
    r'''(?P<skip>\s+|\#[^\n]*)
      | (?P<string>"""(?:[^"\\]|\\.|"(?!""))*""" | \'\'\'(?:[^'\\]|\\.|'(?!\'\'))*\'\'\'
                 | "(?:[^"\\\n]|\\.)*" | '(?:[^'\\\n]|\\.)*')
      | (?P<iri><[^>]*>)
      | (?P<punct>[\[\]();,])
      | (?P<word>(?:\\.|[^\s;,()\[\]"'<\#.\\]|\.(?=[^\s;,()\[\]\#]))+)
      | (?P<dot>\.)''',
    re.S | re.X,
)


# ── Triples, compared without blank-node names ───────────────────────────────


def key(g, node, above=()):
    """A node, or for a blank node the multiset of its statements."""
    if not isinstance(node, BNode):
        return node
    # ponytail: a blank node shared by two statements compares as two copies, and a cycle of
    # blank nodes as a marker; use rdflib.compare if an ontology ever relies on either.
    if node in above:
        return "cycle"
    return frozenset(Counter((p, key(g, o, (*above, node))) for p, o in g.predicate_objects(node)).items())


def canon(g) -> Counter:
    """The graph as a multiset: (s, p, o) for a named subject, (o,) for an anonymous axiom."""
    out = Counter((s, p, key(g, o)) for s, p, o in g if not isinstance(s, BNode))
    inner = {o for o in g.objects() if isinstance(o, BNode)}
    out.update((key(g, s),) for s in set(g.subjects()) if isinstance(s, BNode) and s not in inner)
    return out


def merge(a: Counter, b: Counter) -> Counter:
    """a + b; a triple without a blank node exists once however often it is written."""
    return Counter({k: 1 if not any(isinstance(x, frozenset) for x in k) else n for k, n in (a + b).items()})


def show(g, k) -> str:
    if isinstance(k, tuple):
        return " ".join(show(g, x) for x in k)
    if isinstance(k, frozenset):
        pairs = dict(x for x, _n in k)
        if RDF.first in pairs:
            items = []
            while isinstance(k, frozenset) and RDF.first in (pairs := dict(x for x, _n in k)):
                items.append(show(g, pairs[RDF.first]))
                k = pairs.get(RDF.rest)
            return f"( {' '.join(items)} )"
        return "[ " + " ; ".join(sorted(show(g, x) for x, _n in k)) + " ]"
    if isinstance(k, URIRef):
        return "a" if k == RDF.type else locate.qname(g, k)
    return k.n3(g.namespace_manager) if isinstance(k, rdflib.Literal) else str(k)


# ── Text positions ───────────────────────────────────────────────────────────


def line_rest(text: str, pos: int) -> int:
    """pos, moved past a comment that ends its line: that comment belongs to what is before it."""
    m = re.compile(r"[ \t]*(?:#[^\n]*)?(?=\n|\Z)").match(text, pos)
    return m.end() if m else pos


class Item:
    """One predicate with its objects, or one object: [lead, end) with its comments, [start, end)
    without, and `sep`, the position of the ; or , after it (None for the last)."""

    def __init__(self, lead, start, end, sep, items=()):
        self.lead, self.start, self.end, self.sep, self.items = lead, start, end, sep, items


def split(tokens, lead, text, by):
    """Tokens [(kind, start, end)] as Items, split at each `by` outside brackets."""
    items, depth, run = [], 0, []
    for tok in [*tokens, None]:
        value = text[tok[1] : tok[2]] if tok else by
        if depth == 0 and value == by and (tok is None or tok[0] == "punct"):
            if run:
                item = Item(line_rest(text, lead), run[0][1], run[-1][2], tok[1] if tok else None)
                item.tokens = run
                items.append(item)
            run = []
            lead = tok[2] if tok else lead
            continue
        if tok[0] == "punct":
            depth += (value in "[(") - (value in "])")
        run.append(tok)
    return items


def predicates(text: str, s) -> list[Item]:
    """The predicates of a statement with a named subject, each with its objects."""
    tokens, pos = [], s.begin
    while pos < s.stop:
        m = TOKEN.match(text, pos)
        if not m:
            sys.exit(f"Error: cannot read line {text.count(chr(10), 0, pos) + 1}")
        if m.lastgroup != "skip":
            tokens.append((m.lastgroup, m.start(), m.end()))
        pos = m.end()
    found = split(tokens[1:-1], tokens[0][2], text, ";")
    for p in found:
        p.verb = text[p.tokens[0][1] : p.tokens[0][2]]
        p.items = split(p.tokens[1:], p.tokens[0][2], text, ",")
    return found


def without(text: str, items: list[Item], i: int) -> str:
    """The text without items[i], one of several, its comments and one separator."""
    it = items[i]
    if it.sep is not None:
        return text[: it.lead] + text[line_rest(text, it.sep + 1) :]
    before = items[i - 1]
    kept = text[before.sep + 1 : it.lead]  # the previous item's comment at the end of its line
    kept = f" {kept.strip()}\n   " if kept.strip() else ""
    return text[: before.sep].rstrip() + kept + text[it.end :]


def indent_of(text: str, pos: int) -> str | None:
    """The indent of the line when pos is its first character that is not a space."""
    line = text[text.rfind("\n", 0, pos) + 1 : pos]
    return line if line and not line.strip() else None


# ── The edit ─────────────────────────────────────────────────────────────────


class Edit:
    def __init__(self, root: str):
        self.g, self.files = locate.load(root)
        self.root = Path(root)
        self.original = [f.text for f in self.files]
        self.before = canon(self.parse_all())
        self.removed, self.added = Counter(), Counter()

    # files

    def parse_all(self):
        g = rdflib.Graph()
        for f in self.files:
            try:
                g.parse(data=f.text, format="turtle", publicID=f.path.resolve().as_uri())
            except Exception as e:  # noqa: BLE001
                why = getattr(e, "_why", None) or str(e)
                sys.exit(f"Error: nothing written, {f.path} would not parse: {why}")
        return g

    def write_text(self, f, text: str):
        self.files[self.files.index(f)] = new = locate.of(f.path, text)
        return new

    def file(self, name: str):
        for f in self.files:
            if f.path.resolve() == Path(name).resolve():
                return f
        named = [f for f in self.files if f.path.name == name]
        if len(named) == 1:
            return named[0]
        sys.exit(f"Error: {name} is not one file of the closure: " + ", ".join(str(f.path) for f in self.files))

    def parse(self, f, turtle: str):
        """A graph of the text, read with the prefixes of the file it goes into."""
        head = "\n".join(f.text[s.begin : s.stop] for s in f.statements if locate.is_directive(s))
        g = rdflib.Graph()
        try:
            g.parse(data=f"{head}\n{turtle}\n", format="turtle", publicID=f.path.resolve().as_uri())
        except Exception as e:  # noqa: BLE001
            why = getattr(e, "_why", None) or str(e)
            sys.exit(f"Error: not Turtle with the prefixes of {f.path}: {why}\n  {turtle.strip()[:200]}")
        return g

    # targets

    def target(self, name: str) -> list:
        """The (file, statement) pairs of a term, or the one of FILE.ttl:LINE."""
        m = re.fullmatch(r"(.+\.ttl):(\d+)", name)
        if m and not name.startswith("ttl://"):
            f, line = self.file(m[1]), int(m[2])
            found = [(f, s) for s in f.statements if s.start <= line <= s.end and not locate.is_directive(s)]
            if len(found) != 1:
                sys.exit(f"Error: {len(found)} statements on line {line} of {f.path}, not one")
            return found
        found = locate.index_of(self.g, self.files).get(locate.expand(self.g, name))
        if not found:
            sys.exit(f"Error: {name} is not the subject of a statement in {self.root} or a file it imports")
        return found

    def place(self, args):
        """(file, offset) of the insertion point."""
        if args.after:
            f, s = self.target(args.after)[-1]
            if args.to_file and self.file(args.to_file) is not f:
                sys.exit(f"Error: {args.after} is in {f.path}, not in {args.to_file}")
            return f, line_rest(f.text, s.stop)
        if not args.section:
            if not args.to_file:
                sys.exit("Error: name the place with --after, --section or --file")
            f = self.file(args.to_file)
            return f, len(f.text.rstrip())
        options = [self.file(args.to_file)] if args.to_file else self.files
        found = [(f, sec) for f in options for sec in f.sections if args.section.lower() in sec.title.lower()]
        exact = [x for x in found if x[1].title.lower() == args.section.lower()]
        found = exact or found
        if len(found) != 1:
            titles = "; ".join(f"{f.path}: {sec.title}" for f, sec in found)
            sys.exit(f"Error: {len(found)} sections match {args.section!r}, not one. {titles}")
        f, sec = found[0]
        if sec.statements:
            return f, line_rest(f.text, sec.statements[-1].stop)
        return f, len("\n".join(f.lines[: sec.end]).rstrip())

    # objects

    def object(self, f, turtle: str):
        """The object the Turtle writes, as a key."""
        s, p = URIRef("urn:edit:s"), URIRef("urn:edit:p")
        g = self.parse(f, f"<{s}> <{p}> {turtle}\n.")
        found = canon(g)
        if len(found) != 1 or sum(found.values()) != 1 or next(iter(found))[:2] != (s, p):
            sys.exit(f"Error: not one object: {turtle.strip()[:200]}")
        return next(iter(found))[2]

    def verb(self, f, text: str):
        if text == "a":
            return RDF.type
        return next(self.parse(f, f"<urn:edit:s> {text} <urn:edit:o> .").predicates())

    def stated(self, term: str, verb: str):
        """Each (file, statement, predicates, predicate index, object index, key) of a property."""
        for f, s in self.target(term):
            preds = predicates(f.text, s)
            wanted = self.verb(f, verb)
            for i, p in enumerate(preds):
                if self.verb(f, p.verb) == wanted:
                    for j, o in enumerate(p.items):
                        yield f, s, preds, i, j, self.object(f, f.text[o.start : o.end])

    # commands

    def add(self, term, verb, turtle):
        f, s = self.target(term)[0]
        subject, prop = locate.expand(self.g, s.subject), self.verb(f, verb)
        found = list(self.stated(term, verb))
        if found:
            f, s, preds, i, _j, _k = found[-1]
        new = self.object(f, turtle)
        if any(k == new for *_rest, k in found):
            sys.exit(f"Error: already stated: {show(self.g, (subject, prop, new))}")
        if found:
            last = preds[i].items[-1]
            indent = indent_of(f.text, last.start) if len(preds[i].items) > 1 else None
            text = f" ,\n{indent}{turtle}" if indent else f", {turtle}"
        else:
            last = predicates(f.text, s)[-1]
            text = f" ;\n{indent_of(f.text, last.start) or '    '}{verb} {turtle}"
        self.write_text(f, f.text[: last.end] + text + f.text[last.end :])
        self.added[(subject, prop, new)] += 1

    def set(self, term, verb, turtle, old):
        found = list(self.stated(term, verb))
        if old is not None:
            found = [x for x in found if x[5] == self.object(x[0], old)]
        if len(found) != 1:
            hint = "" if old is not None else "; choose one with --old, or use add"
            sys.exit(f"Error: {term} has {len(found)} matching objects of {verb}, not one{hint}")
        f, s, preds, i, j, was = found[0]
        subject, prop, new = locate.expand(self.g, s.subject), self.verb(f, verb), self.object(f, turtle)
        if any(x[5] == new for x in self.stated(term, verb)):
            sys.exit(f"Error: already stated: {show(self.g, (subject, prop, new))}")
        o = preds[i].items[j]
        self.write_text(f, f.text[: o.start] + turtle + f.text[o.end :])
        self.removed[(subject, prop, was)] += 1
        self.added[(subject, prop, new)] += 1

    def remove(self, term, verb, turtle):
        subject = locate.expand(self.g, self.target(term)[0][1].subject)
        any_found = False
        while True:
            found = [x for x in self.stated(term, verb) if turtle is None or x[5] == self.object(x[0], turtle)]
            if not found:
                break
            any_found = True
            f, s, preds, i, j, k = found[0]
            triple = (subject, self.verb(f, verb), k)
            # A triple written twice is one triple; two equal blank nodes are two.
            self.removed[triple] = self.removed[triple] + 1 if isinstance(k, frozenset) else 1
            if len(preds[i].items) > 1:
                self.write_text(f, without(f.text, preds[i].items, j))
            elif len(preds) > 1:
                self.write_text(f, without(f.text, preds, i))
            elif len(self.target(term)) > 1:
                self.cut(f, s)
            else:
                sys.exit(f"Error: that is the only statement of {term}; use delete")
        if not any_found:
            sys.exit(f"Error: not stated: {term} {verb} {turtle or ''}".rstrip())

    def cut(self, f, s) -> str:
        """Remove a statement with the comment lines directly above it, and return them."""
        text = f.text
        a = s.begin
        start = text.rfind("\n", 0, a) + 1
        if not text[start:a].strip():
            a = start
            first = s.start - 1  # 0-based line of the statement
            k = first
            while k > 0 and f.lines[k - 1].lstrip().startswith("#"):
                k -= 1
            # The comment under a banner is the section's, not the statement's.
            if not any(locate.BANNER.match(line) for line in f.lines[k:first]):
                a -= sum(len(line) + 1 for line in f.lines[k:first])
        b = line_rest(text, s.stop)
        head = text[:a].rstrip()
        self.write_text(f, head + (text[b:] if head else text[b:].lstrip("\n")))
        return text[a:b].strip("\n")

    def put(self, where, block: str):
        f, at = where
        head = f.text[:at]
        self.write_text(f, head + ("\n\n" if head else "") + block.strip("\n") + (f.text[at:] or "\n"))

    def block(self, f, text: str):
        """The graph of new statements, none of them a directive."""
        if any(locate.is_directive(s) for s in locate.scan(text)):
            sys.exit(f"Error: write the @prefix lines in the header of {f.path}, not in the block")
        g = self.parse(f, text)
        if not len(g):
            sys.exit("Error: the block on stdin states nothing")
        return g

    def insert(self, args, text):
        where = self.place(args)
        new = self.block(where[0], text)
        known = sorted({show(self.g, s) for s in new.subjects() if isinstance(s, URIRef) and (s, None, None) in self.g})
        if known:
            sys.exit(f"Error: already a subject: {', '.join(known)}; use add, set or replace")
        self.put(where, text)
        self.added += canon(new)

    def replace(self, name, text):
        found = self.target(name)
        if len(found) != 1:
            places = ", ".join(f"{f.path}:{s.start}" for f, s in found)
            sys.exit(f"Error: {name} has {len(found)} statements; name one of {places}")
        f, s = found[0]
        old, new = self.parse(f, f.text[s.begin : s.stop]), self.block(f, text)
        named = [{x for x in g.subjects() if isinstance(x, URIRef)} for g in (old, new)]
        if named[0] != named[1]:
            sys.exit("Error: the block has another subject; use rename.py, or insert and delete")
        self.write_text(f, f.text[: s.begin] + text.strip() + f.text[s.stop :])
        a, b = canon(old), canon(new)
        self.removed, self.added = a - b, b - a

    def delete(self, name):
        found = self.target(name)
        for f, s in found:
            self.removed = merge(self.removed, canon(self.parse(f, f.text[s.begin : s.stop])))
        for f, s in reversed(found):  # from the end, so the earlier positions stay true
            self.cut(self.file(str(f.path)), s)
        if len({s.subject for _f, s in found}) != 1 or found[0][1].subject == "[":
            return
        uri = locate.expand(self.g, found[0][1].subject)
        after = self.parse_all()
        if (uri, None, None) in after:
            return  # one of several statements, named by its line
        names = re.compile(f"{token(locate.qname(self.g, uri)).pattern}|<{re.escape(str(uri))}>")
        users = [
            f"{f.path}:{s.start} {s.subject}"
            for f in self.files
            for s in f.statements
            if not locate.is_directive(s) and names.search(f.text[s.begin : s.stop])
        ]
        if (None, None, uri) in after or (None, uri, None) in after:
            sys.exit(f"Error: {name} is still used; nothing written. Named in:\n  " + "\n  ".join(users))
        if users:
            print("still named in the text of:\n  " + "\n  ".join(users))

    def move(self, name, args):
        found = self.target(name)
        if args.after and {id(s) for _f, s in self.target(args.after)} & {id(s) for _f, s in found}:
            sys.exit("Error: --after names the statement that moves")
        if args.after and re.fullmatch(r"(.+\.ttl):(\d+)", args.after):  # the cut can shift the line
            sys.exit("Error: move takes a term for --after, not a line")
        blocks = [self.cut(self.file(str(f.path)), s) for f, s in reversed(found)]
        self.put(self.place(args), "\n\n".join(reversed(blocks)))

    def deprecate(self, term, by):
        self.add(term, self.short(term, OWL.deprecated), "true")
        if by:
            self.target(by)
            self.add(term, self.short(term, DCTERMS.isReplacedBy), self.short(term, locate.expand(self.g, by)))

    def short(self, term, uri) -> str:
        """The IRI as the term's file can write it: a qname when it declares the prefix."""
        f, _s = self.target(term)[0]
        for s in f.statements:
            m = re.match(r"(?:@prefix|PREFIX)\s+([\w.-]*:)\s*<([^>]*)>", f.text[s.begin : s.stop], re.I)
            if m and str(uri).startswith(m[2]) and re.fullmatch(r"[A-Za-z_][\w-]*", str(uri)[len(m[2]) :]):
                return m[1] + str(uri)[len(m[2]) :]
        return f"<{uri}>"

    # the check and the write

    def finish(self, dry_run: bool):
        after = canon(self.parse_all())
        expected = merge(self.before - self.removed, self.added)
        if after != expected:
            lines = [f"  unexpected: {show(self.g, k)[:200]}" for k in after - expected]
            lines += [f"  lost:       {show(self.g, k)[:200]}" for k in expected - after]
            sys.exit("Error: the edit would change other triples; nothing written\n" + "\n".join(lines))
        for mark, triples in (("-", self.before - after), ("+", after - self.before)):
            for line in sorted(show(self.g, k) for k in triples):
                print(f"{mark} {line if len(line) <= 240 else line[:239] + '…'}")
        changed = [(f, was) for f, was in zip(self.files, self.original) if f.text != was]
        if not changed:
            print("no change")
        for f, was in changed:
            print(f"{f.path}: {'would change' if dry_run else 'changed'}")
            if dry_run:
                name = str(f.path)
                print("\n".join(difflib.unified_diff(was.splitlines(), f.text.splitlines(), name, name, "", "", 1, "")))
        if dry_run:
            return
        raw = [(f.path, f.path.read_bytes()) for f, _was in changed]
        for (path, was), (f, _was) in zip(raw, changed):
            path.write_text(f.text, encoding="utf-8", newline="\r\n" if b"\r\n" in was else "\n")
        try:
            locate.closure.load(self.root)  # an edit of owl:imports can name a missing file
        except locate.closure.ClosureError as e:
            for path, was in raw:
                path.write_bytes(was)
            sys.exit(f"Error: the closure does not load after the edit, restored: {e}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    for name in ("add", "set", "remove", "insert", "replace", "delete", "move", "deprecate"):
        c = sub.add_parser(name)
        c.add_argument("file")
        if name != "insert":
            c.add_argument("term")
        if name in ("add", "set", "remove"):
            c.add_argument("property")
            c.add_argument("object", nargs="?" if name == "remove" else None)
            c.add_argument("--text", action="store_true", help="the object is plain text, not Turtle")
        if name == "set":
            c.add_argument("--old", help="the object to replace, in Turtle")
        if name in ("insert", "move"):
            c.add_argument("--after", metavar="TARGET")
            c.add_argument("--section", help="a part of the section title, case-insensitive")
            c.add_argument("--file", dest="to_file", help="a file of the closure (a path or a file name)")
        if name == "deprecate":
            c.add_argument("--by", metavar="TERM", help="the term that replaces it")
        c.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    turtle = getattr(args, "object", None)
    if turtle == "-":
        turtle = sys.stdin.read().strip()
    if turtle is not None and args.text:
        for raw, escaped in (("\\", "\\\\"), ('"', '\\"'), ("\n", "\\n"), ("\r", "\\r"), ("\t", "\\t")):
            turtle = turtle.replace(raw, escaped)
        turtle = f'"{turtle}"'

    e = Edit(args.file)
    match args.command:
        case "add":
            e.add(args.term, args.property, turtle)
        case "set":
            e.set(args.term, args.property, turtle, args.old)
        case "remove":
            e.remove(args.term, args.property, turtle)
        case "insert":
            e.insert(args, sys.stdin.read())
        case "replace":
            e.replace(args.term, sys.stdin.read())
        case "delete":
            e.delete(args.term)
        case "move":
            e.move(args.term, args)
        case "deprecate":
            e.deprecate(args.term, args.by)
    e.finish(args.dry_run)


if __name__ == "__main__":
    main()
