"""Bounded equality and inequality reasoning over canonical STRING cells."""

from dataclasses import dataclass


@dataclass(frozen=True)
class StringRelation:
    equal: bool
    capacity: int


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
