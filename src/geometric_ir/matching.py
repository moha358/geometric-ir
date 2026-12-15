"""Cross-revision occurrence matching between two IR documents (data-model.md §7), pure Python.

The rules and their order are cad-to-usd-bridge's (matching.py), applied per matched parent:

1. uuid          explicit AP242 occurrence UUID, 1:1. If the new revision carries UUIDs, an old
                 occurrence whose UUID is gone is REMOVED (no fallback to weaker signals).
2. exact         same kind, name, shape fingerprint and local placement; unique both ways.
3. unique_name   the name occurs once among the old siblings and once among the new siblings,
                 and at least one of fingerprint / placement is unchanged. Among identical parts
                 (a fingerprint shared by two or more part siblings, on either side) the placement
                 must be unchanged: CAD systems number duplicate labels (Bolt, Bolt001, ...) and may
                 give a new part a deleted part's label (ADR 0007).
4. renamed       parts only: same fingerprint and placement, unique both ways, and neither name
                 survives on the other side.

Geometry that an assembly carries itself (origin "assembly_geometry", ADR 0009) has no placement in
the file, so an unchanged transform says nothing about it: rule 3 is not used for it. Its fingerprint
contains its position, which rules 2 and 4 require. It is never matched to a component occurrence.

An old occurrence left over with plausible candidates (same name, or same fingerprint for a part)
is AMBIGUOUS; one without candidates is REMOVED. Descendants of an unmatched occurrence are
REMOVED with it; new occurrences not matched are ADDED. Sibling order is never used as evidence.
The two roots are always matched to each other (rule ``root``, no changes reported).
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from .model import Document, Occurrence

#: Placement comparison tolerance: mm for translations, unitless for rotation entries.
PLACEMENT_TOLERANCE = 1e-4
#: Fingerprint used for assembly occurrences, which have no definition.
ASSEMBLY_FINGERPRINT = "assembly"
UUID_SCHEME = "ap242_uuid"
RULES = ("root", "uuid", "exact", "unique_name", "renamed")


@dataclass
class Decision:
    """What happened to one occurrence. ``old`` / ``new`` are occ_ids in the old / new document."""

    status: str  # matched | ambiguous | removed | added
    name: str
    old: str | None = None
    new: str | None = None
    rule: str | None = None
    changes: list[str] = field(default_factory=list)  # renamed / moved / shape_changed (matched only)
    candidates: list[str] = field(default_factory=list)  # candidate names (ambiguous only)
    reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"status": self.status, "name": self.name, "old": self.old, "new": self.new}
        for key in ("rule", "changes", "candidates", "reason"):
            value = getattr(self, key)
            if value not in (None, []):
                out[key] = value
        return out


@dataclass
class _Signals:
    occ: Occurrence
    fingerprint: str

    @property
    def kind(self) -> str:
        return self.occ.kind

    @property
    def name(self) -> str:
        return self.occ.name

    @property
    def origin(self) -> str:
        return self.occ.origin

    @property
    def uuid(self) -> str | None:
        pid = self.occ.persistent_id
        return pid.value if pid is not None and pid.scheme == UUID_SCHEME else None

    @property
    def transform(self) -> tuple[float, ...]:
        return self.occ.transform


def same_place(a: tuple[float, ...], b: tuple[float, ...]) -> bool:
    return all(abs(x - y) <= PLACEMENT_TOLERANCE for x, y in zip(a, b, strict=True))


def _changes(o: _Signals, n: _Signals) -> list[str]:
    out = []
    if o.name != n.name:
        out.append("renamed")
    if not same_place(o.transform, n.transform):
        out.append("moved")
    if o.kind == "part" and o.fingerprint != n.fingerprint:
        out.append("shape_changed")
    return out


def _remove(items: list[_Signals], item: _Signals) -> None:
    """Remove by identity: two siblings may carry identical signals."""
    for i, x in enumerate(items):
        if x is item:
            del items[i]
            return
    raise ValueError("item not in list")


def _match_siblings(old: list[_Signals], new: list[_Signals]):
    """Returns (pairs as (old, new, rule), unmatched old as (old, status, candidate names, reason))."""
    rem_old, rem_new = list(old), list(new)
    pairs: list[tuple[_Signals, _Signals, str]] = []
    unmatched: list[tuple[_Signals, str, list[str], str]] = []

    def take(o: _Signals, n: _Signals, rule: str) -> None:
        pairs.append((o, n, rule))
        _remove(rem_old, o)
        _remove(rem_new, n)

    # 1. explicit UUIDs
    if any(n.uuid for n in new):
        by_uuid = Counter(n.uuid for n in new if n.uuid)
        for o in [o for o in rem_old if o.uuid]:
            cands = [n for n in rem_new if n.uuid == o.uuid and n.kind == o.kind]
            if len(cands) == 1 and by_uuid[o.uuid] == 1:
                take(o, cands[0], "uuid")
            else:
                _remove(rem_old, o)
                reason = "UUID not present in the new revision" if not cands else "UUID is not unique in the new revision"
                unmatched.append((o, "removed" if not cands else "ambiguous", [n.name for n in cands], reason))

    # 2. exact: same kind, name, shape and placement, unique both ways
    def exact(o: _Signals, n: _Signals) -> bool:
        return (o.kind == n.kind and o.origin == n.origin and o.name == n.name and o.fingerprint == n.fingerprint
                and same_place(o.transform, n.transform))

    for o in list(rem_old):
        cands = [n for n in rem_new if exact(o, n)]
        if len(cands) == 1 and sum(exact(x, cands[0]) for x in rem_old) == 1:
            take(o, cands[0], "exact")

    # 3. name unique on both sides (over the full sibling sets), plus shape or placement unchanged;
    #    among identical parts a unique name is not enough without the same placement (ADR 0007)
    old_names = Counter(o.name for o in old)
    new_names = Counter(n.name for n in new)
    old_shapes = Counter(o.fingerprint for o in old if o.kind == "part")
    new_shapes = Counter(n.fingerprint for n in new if n.kind == "part")
    for o in list(rem_old):
        if old_names[o.name] != 1 or new_names[o.name] != 1 or o.origin == "assembly_geometry":
            continue
        cands = [n for n in rem_new if n.name == o.name and n.kind == o.kind and n.origin == o.origin]
        if len(cands) != 1:
            continue
        n = cands[0]
        among_identical = o.kind == "part" and (old_shapes[o.fingerprint] > 1 or new_shapes[n.fingerprint] > 1)
        if same_place(o.transform, n.transform) or (o.fingerprint == n.fingerprint and not among_identical):
            take(o, n, "unique_name")

    # 4. renamed part: same shape and placement, unique both ways, names do not survive
    def same_body(o: _Signals, n: _Signals) -> bool:
        return (o.kind == n.kind == "part" and o.origin == n.origin and o.fingerprint == n.fingerprint
                and same_place(o.transform, n.transform))

    for o in [o for o in rem_old if o.kind == "part"]:
        if new_names[o.name]:
            continue
        cands = [n for n in rem_new if same_body(o, n) and not old_names[n.name]]
        if len(cands) == 1 and sum(same_body(x, cands[0]) for x in rem_old) == 1:
            take(o, cands[0], "renamed")

    # leftovers
    for o in rem_old:
        cands = [n for n in rem_new if n.kind == o.kind
                 and (n.name == o.name or (o.kind == "part" and n.fingerprint == o.fingerprint))]
        if cands:
            unmatched.append((o, "ambiguous", sorted(n.name for n in cands),
                              "candidates exist but no rule identifies one with enough evidence"))
        else:
            unmatched.append((o, "removed", [], "no candidate in the new revision"))
    return pairs, unmatched


def _signals(fingerprints: Mapping[str, str], occ: Occurrence) -> _Signals:
    if occ.kind == "part" and occ.definition_id is not None:
        return _Signals(occ, fingerprints[occ.definition_id])
    return _Signals(occ, ASSEMBLY_FINGERPRINT)


def match_documents(old: Document, new: Document) -> list[Decision]:
    """Match every occurrence of ``old`` against ``new``. Each occurrence of either document
    appears in exactly one decision."""
    return match_occurrences(
        old.observed.root, new.observed.root,
        {k: d.fingerprint for k, d in old.observed.definitions.items()},
        {k: d.fingerprint for k, d in new.observed.definitions.items()},
    )


def match_occurrences(old_root: Occurrence, new_root: Occurrence, old_fingerprints: Mapping[str, str],
                      new_fingerprints: Mapping[str, str]) -> list[Decision]:
    """``match_documents`` on two occurrence trees, for a consumer that keeps the previous revision
    in its own form (cad-to-usd-bridge's part map) rather than as a whole IR document.

    ``*_fingerprints`` map each part's ``definition_id`` to its shape fingerprint. ``occ_id`` values
    must be unique within each tree; decisions refer to occurrences by them.
    """
    decisions: list[Decision] = []

    def added(occ: Occurrence) -> None:
        for o in occ.walk():
            decisions.append(Decision("added", o.name, new=o.occ_id))

    def visit(o_parent: Occurrence, n_parent: Occurrence) -> None:
        olds = [_signals(old_fingerprints, c) for c in o_parent.children]
        news = [_signals(new_fingerprints, c) for c in n_parent.children]
        pairs, unmatched = _match_siblings(olds, news)
        for o, n, rule in pairs:
            decisions.append(Decision("matched", n.name, o.occ.occ_id, n.occ.occ_id, rule, _changes(o, n)))
            visit(o.occ, n.occ)
        for o, status, cands, reason in unmatched:
            decisions.append(Decision(status, o.name, old=o.occ.occ_id, candidates=cands, reason=reason))
            for sub in list(o.occ.walk())[1:]:
                decisions.append(Decision("removed", sub.name, old=sub.occ_id,
                                          reason=f"parent {o.occ.occ_id} was {status}"))
        matched_new = {id(n.occ) for _, n, _ in pairs}
        for c in n_parent.children:
            if id(c) not in matched_new:
                added(c)

    decisions.append(Decision("matched", new_root.name, old_root.occ_id, new_root.occ_id, "root"))
    visit(old_root, new_root)
    return decisions


def summarise(decisions: list[Decision]) -> dict[str, Any]:
    counts = Counter(d.status for d in decisions)
    by_rule = Counter(d.rule for d in decisions if d.status == "matched")
    return {
        "matched": counts["matched"], "ambiguous": counts["ambiguous"],
        "removed": counts["removed"], "added": counts["added"],
        "matched_by_rule": {r: by_rule[r] for r in RULES if by_rule[r]},
    }
