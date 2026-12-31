# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.11.0] - 2026-12-31

### Added
- `scripts/edit.py`: edits statements in place, with the comments and the layout kept — `add`, `set` (`--old` chooses one of several objects), `remove`, `insert`, `replace`, `delete`, `move` and `deprecate`; `--text` takes a plain string, `-` reads stdin; `FILE.ttl:LINE` names an anonymous axiom; a restriction matches by its content. Before the write, the triples after the edit are compared with the ones before it, less those removed, plus those added; any other difference exits 1 with nothing written. `delete` refuses a term that is still used. `--dry-run` prints the triples and a text diff
- `tests/fixtures/edit/` and `tests/run.sh` cases for `edit.py`
- `SKILL.md`: "Editing the Ontology (edit.py)"

### Changed
- `locate.py`: a scanned statement has its character offsets
- `SKILL.md`: the two workflows read the ontology by section and term with the scripts, not the whole file

### Fixed
- `README.md`: the version section said 1.0.0; it now refers to the changelog

## [1.10.0] - 2026-11-30

### Added
- `scripts/closure.py`: loads a Turtle file and, transitively, every `owl:imports` target that is a local file (a relative IRI resolves against the importing file) into one graph; an `http:` import is not fetched and prints a note; a missing file and a parse error name the file (and the line)
- `locate.py anchor --file F`: the file of the closure a new term goes into
- `tests/fixtures/split/` (a root that imports a file that imports another) and `tests/run.sh` cases for each script on it
- `SKILL.md` and `README.md`: "An Ontology Split into Files (owl:imports)"

### Changed
- `validate.py`, `lookup.py`, `list.py`, `ttl2mermaid.py`, `locate.py` and `rename.py` read the `owl:imports` closure of the file they are given; a file with no `owl:imports` gives the same result as before
- `validate.py` lists the files of a closure of more than one file; `--changed-since` diffs every file
- `lookup.py`: a `ttl://root.ttl/prefix:Name` reference resolves a term of any file of the root's closure; a bare name finds the one TTL that no other TTL under `--base-dir` imports
- `locate.py`: `outline`, `where`, `text` and `anchor` print each line range with its file when the closure has more than one file; `header` reads the root
- `rename.py`: rewrites every file of the closure, never rewrites a file of the closure through `--cite`, and restores every changed file when the closure does not parse after the write

### Fixed
- `rename.py`: "named by" no longer lists `[` for a statement whose subject is an anonymous `[ ]` block

## [1.9.0] - 2026-11-17

### Added
- `scripts/rename.py`: renames a term — every whole-token occurrence in the TTL, its `rdfs:label` (`--label`), and its qname and `ttl://` citations in the files and directories of `--cite`; prints each changed file with its count and the other terms that name it (`named by:`); `--dry-run`; exit 1 for an unknown term, a name already in the file, or a label count other than one; restores the file when it does not parse after the write. It reuses `locate.py`'s loader, scanner and qname helpers
- `tests/fixtures/rename.ttl` and `tests/run.sh` cases for `rename.py`
- `SKILL.md`: "Renaming a term (rename.py)"

## [1.8.0] - 2026-11-17

### Added
- `scripts/locate.py`: positions in a Turtle file, so it is not read or edited with grep — `header` (prefixes, ontology IRI, `owl:versionInfo`, the comments around them), `outline` (banner sections with line ranges and term counts), `where` (each term's line range and section; exit 1 when absent), `text` (terms whose literals match a case-insensitive regex, optionally of one property, with a snippet), `anchor` (the last term of a type, prefix and section, and the line to insert after). A scanner skips strings, triple-quoted strings, IRIs, comments and `[ ]` blocks to find where each statement ends
- `tests/fixtures/locate.ttl` and `tests/run.sh` cases for each `locate.py` command
- `SKILL.md`: "Positions in the File (locate.py)" with the rule never to grep a TTL file
- `validate.py --check-names`: errors `label-count`, `label-unique`, `label-format`, `label-case`, `type-in-name`, `separator`, `definition`, `exempt-reason` (OBO Foundry principle 12; Schober et al. 2009, BMC Bioinformatics 10:125; W3C vocabulary principles 2.2)
- `validate.py --check-wording`: warnings `article`, `conjunction`, `negation`, `verb`, `abbreviation` on the words of a local name and its label, and `genus` for a subclass label that does not end with any superclass's label
- `validate.py --check-header`: errors `version-iri`, `prior-version` on the `owl:Ontology` and `replacement` on a deprecated term without `dcterms:isReplacedBy` (W3C 2.3, 2.4)
- `validate.py --config FILE` (default `ontology-tools.toml` next to the TTL): the word lists of the naming checks
- `validate.py --changed-since REF`: the naming checks read only the terms whose statements `git diff REF` changes (line ranges from `locate.py`)
- `ot:exempt "<rule>: <reason>"` on a term exempts it from one rule
- `SKILL.md`: "Naming checks (validate.py)" with the rules, their sources, the config and the exemption
- `tests/fixtures/names.ttl`, `names.toml` and `tests/run.sh` cases for each rule, the config, the exit codes and `--changed-since`

### Changed
- `validate.py` exits 1 on an error finding, and with `--strict` on a warning; it exited 0 after any warning

## [1.7.0] - 2026-08-31

### Added
- `scripts/ttl2mermaid.py`: emit a Mermaid `classDiagram` for a scoped slice of an ontology — `--root prefix:Class` draws that class and all transitive subclasses; `--prefix p` draws one namespace; `--individuals` includes named individuals; nodes show datatype properties and `owl:Restriction` bounds; edges show `rdfs:subClassOf`, object-property associations, and disjointness from `owl:disjointWith` / `owl:AllDisjointClasses`; stderr reports classes and properties outside the view
- `tests/fixtures/mermaid.ttl`: smoke-test fixture for ttl2mermaid.py covering subclass edges, object-property associations, disjointness, cardinality restrictions, union domains, and named individuals
- `tests/run.sh`: tests for ttl2mermaid.py (`--root`, `--individuals`, union-domain propagation, individual suppression without the flag)
- `SKILL.md`: contradiction-checking step in the validation workflow; `draw` trigger and ttl2mermaid.py usage section

### Fixed
- `tests/run.sh`: literal-rendering test now uses the full `ttl://orphans.ttl/ex:Bounded` form, which is required when the fixtures directory contains more than one TTL file

## [1.6.0] - 2026-08-27

### Added
- `validate.py --orphan-exclude-type TYPE`: exclude all terms of a given `rdf:type` from the orphan report; repeatable; accepts full URI, qname, or bare local name — use when a type's instances are terminal by design (vendor facts, named invariants)
- `tests/run.sh` + `tests/fixtures/orphans.ttl`: smoke tests for the orphan check; each fixture term declares its expected verdict and the script asserts the output matches

### Fixed
- `validate.py --check-orphans`: terms referenced only inside `rdfs:comment` prose are no longer flagged as orphans — qname (`payroc:replayWindow`) and distinctive bare local name (`Inv_RecordBeforeCall`, any name with `_` or ≥2 capitals) both count; plain words like `Credit` are not matched
- `lookup.py`: numeric and boolean literals print bare (`owl:cardinality 1`, not `'1'`); untyped string literals keep their quotes

## [1.5.0] - 2026-08-27

### Fixed
- `lookup.py`: blank-node objects now expand inline — `owl:Restriction` shows as `[ owl:onProperty … ; owl:cardinality N ]`; `owl:unionOf` as `( A | B )`; `owl:oneOf` as `{ a b }`; `owl:inverseOf` properties as `[ owl:inverseOf p ]`
- `lookup.py --closure`: disjointness now includes inherited memberships — if any ancestor class is a member of `owl:AllDisjointClasses`, its disjoint partners are reported with `(via AncestorClass)` tags
- `lookup.py`: trailing punctuation (`.,;:)]`) stripped from refs before resolving — fixes false dangling-ref errors when grep captures end-of-sentence citations

## [1.4.0] - 2026-08-27

### Added
- `lookup.py`: multiple refs as positional args; stdin mode (`-`); bare `prefix:Name` accepted when base-dir contains a single TTL; refs grouped with blank lines; exit 1 listing all unresolved refs (dangling-ref check for free)
- `lookup.py --closure`: assembles the full constraint picture for a class — its own triples, inherited restrictions via transitive `rdfs:subClassOf`, disjointness memberships, and every property with it as `rdfs:domain` / `rdfs:range`
- `validate.py`: default check for undeclared IRIs inside OWL axioms — `owl:onProperty`, `owl:allValuesFrom`, `owl:someValuesFrom`, `owl:onClass`, `owl:hasValue`, and items in `owl:members` / `owl:unionOf` / `owl:intersectionOf` lists; catches typos that parse silently and disable the axiom
- `validate.py --check-orphans`: reports declared classes, properties, and named individuals that are never referenced by any other term

## [1.3.0] - 2026-08-27

### Fixed
- `validate.py`: skip anonymous blank nodes when counting classes and properties — counts now match `list.py` and `--check-labels` no longer emits spurious `No rdfs:label on n0…` warnings for anonymous `owl:Class` expressions

## [1.2.0] - 2026-08-26

### Added
- `lookup.py` — resolve a `ttl://filename.ttl/prefix:LocalName` reference and return all triples for that subject; avoids loading the whole TTL to look up one term
- `list.py` — compact ontology index (classes with subClassOf, properties with domain/range, named individuals grouped by type); optional filter arg for term search returning `ttl://` refs
- Standard namespace prefixes section in SKILL.md with copy-paste block and common-mistake table
- Skill now covers browse/search and `ttl://` resolution in addition to validate and decision-apply

### Changed
- Renamed project and plugin from `claude-ontology-validator` to `ontology-tools`
- Renamed skill from `ontology-validator` to `ontology-tools`
- Updated frontmatter description to cover all four capabilities
- Added `Write` to `allowed_tools`

### Fixed
- `validate.py`: skip blank nodes in `--check-labels` check (anonymous classes cannot have labels)

## [1.1.0] - 2026-08-19

### Added
- Detect untyped named individuals (non-external subjects with no `rdf:type`)
- Detect undeclared internal targets in `rdfs:domain`, `rdfs:range`, `rdfs:subClassOf`

## [1.0.0] - 2026-08-19

### Added
- Validate Turtle (.ttl) ontology syntax and triple count via rdflib
- Check `rdfs:label` and `rdfs:range` coverage with `--check-labels` / `--check-ranges`
- List all terms in a namespace prefix with `--namespace`
- Apply ontology to implementation decisions: PASS / FAIL / MISMATCH / ONTOLOGY GAP verdicts
- Named invariant (`*:Inv_*`) extraction and enforcement with grep evidence
- Skill triggers: "validate ontology", "check against ontology", "ontology gap", "audit domain model"

[Unreleased]: https://github.com/full-stack-biz/ontology-tools/compare/v1.6.0...HEAD
[1.6.0]: https://github.com/full-stack-biz/ontology-tools/compare/v1.5.0...v1.6.0
[1.5.0]: https://github.com/full-stack-biz/ontology-tools/compare/v1.4.0...v1.5.0
[1.4.0]: https://github.com/full-stack-biz/ontology-tools/compare/v1.3.0...v1.4.0
[1.3.0]: https://github.com/full-stack-biz/ontology-tools/compare/v1.2.0...v1.3.0
[1.2.0]: https://github.com/full-stack-biz/ontology-tools/compare/v1.1.0...v1.2.0
[1.1.0]: https://github.com/full-stack-biz/ontology-tools/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/full-stack-biz/ontology-tools/releases/tag/v1.0.0
