"""Bounded equality and inequality reasoning over canonical STRING cells."""

from dataclasses import dataclass
from itertools import chain, combinations


@dataclass(frozen=True)
class StringRelation:
    equal: bool
    capacity: int


def affected_string_peers(written, relations, orders):
    """Find unchanged cells connected to a written cell by a STRING fact."""
    neighbors = {}
    for left, right in chain(relations, orders):
        neighbors.setdefault(left, set()).add(right)
        neighbors.setdefault(right, set()).add(left)
    reached = written & neighbors.keys()
    pending = list(reached)
    while pending:
        for peer in neighbors[pending.pop()] - reached:
            reached.add(peer)
            pending.append(peer)
    return reached - written


def equal_string_group(key, relations):
    """Return all proven equal cells and their smallest known capacity."""
    peers = {key}
    capacity = 254
    pending = [(pair, relation.capacity) for pair, relation in relations.items() if relation.equal]
    while pending:
        disconnected = []
        for pair, limit in pending:
            if pair.isdisjoint(peers):
                disconnected.append((pair, limit))
            else:
                peers.update(pair)
                capacity = min(capacity, limit)
        if len(disconnected) == len(pending):
            break
        pending = disconnected
    return peers, capacity


def unequal_string_neighbors(peers, relations):
    """Find endpoints directly unequal to any member of an equality group."""
    return set().union(*(pair - peers for pair, relation in relations.items()
                         if not relation.equal and not pair.isdisjoint(peers)))


def compare_string_groups(left, right, relations):
    """Return known equality, known inequality, or None for either outcome."""
    direct = relations.get(frozenset((left, right)))
    if direct is not None:
        return direct.equal
    peers, _ = equal_string_group(left, relations)
    if right in peers:
        return True
    unequal = unequal_string_neighbors(peers, relations)
    if unequal:
        right_peers, _ = equal_string_group(right, relations)
        if not right_peers.isdisjoint(unequal):
            return False
    return None


def merge_string_relations(paths, limit):
    """Keep bounded comparisons proved by every continuing path."""
    paths = tuple(paths)
    first = paths[0][0]
    if all(relations == first for relations, _, _ in paths[1:]):
        return first.copy()

    endpoints = [set().union(*relations) for relations, _, _ in paths]
    eligible = set().union(*endpoints)
    for keys, (_, constants, defined) in zip(endpoints, paths, strict=True):
        eligible = {key for key in eligible & defined if key in keys or type(constants.get(key)) is str}
    if len(eligible) < 2:
        return {}

    # Try existing links before implied pairs so the budget preserves direct evidence.
    shared = (pair for pair in first if all(pair in relations for relations, _, _ in paths[1:]))
    direct = (pair for relations, _, _ in paths for pair in relations)
    implied = (frozenset(pair) for keys in endpoints
               for pair in combinations(sorted(keys & eligible, key=repr), 2))
    seen = set()
    merged = {}
    proofs = [_string_path_proof(relations, constants, defined) for relations, constants, defined in paths]
    for pair in chain(shared, direct, implied):
        if pair in seen or not pair <= eligible:
            continue
        seen.add(pair)
        left, right = pair
        relation = proofs[0](left, right)
        if relation is None:
            continue
        capacity = relation.capacity
        for proof in proofs[1:]:
            alternative = proof(left, right)
            if alternative is None or alternative.equal != relation.equal:
                break
            capacity = max(capacity, alternative.capacity)
        else:
            merged[pair] = StringRelation(relation.equal, capacity)
            if len(merged) == limit:
                break
    return merged


def _string_path_proof(relations, constants, defined):
    groups = {}

    def group(key):
        if key not in groups:
            peers, capacity = equal_string_group(key, relations)
            known = {constants[peer] for peer in peers & defined if type(constants.get(peer)) is str}
            value = next(iter(known)) if len(known) == 1 else None
            if value is not None:
                capacity = min(capacity, len(value))
            facts = peers, capacity, unequal_string_neighbors(peers, relations), value
            groups.update(dict.fromkeys(peers, facts))
        return groups[key]

    def prove(left, right):
        left_peers, capacity, unequal, left_value = group(left)
        if right in left_peers:
            return StringRelation(True, capacity)
        right_peers, _, _, right_value = group(right)
        if not unequal.isdisjoint(right_peers):
            return StringRelation(False, 254)
        if left_value is not None and right_value is not None:
            return StringRelation(left_value == right_value, max(len(left_value), len(right_value)))
        return None

    return prove
