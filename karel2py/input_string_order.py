"""Bounded relative order proofs between stable STRING cells."""

from functools import cache
from itertools import chain, combinations, permutations

from .input_string_relations import StringRelation, compare_string_groups, equal_string_group


STRING_ORDER_SIGNS = {
    '<': frozenset((-1,)), '<=': frozenset((-1, 0)),
    '>': frozenset((1,)), '>=': frozenset((0, 1)),
}


def _string_order_edges(orders, relations):
    edges = {}
    for pair, relation in relations.items():
        if relation.equal:
            left, right = pair
            edges.setdefault(left, {})[right] = False
            edges.setdefault(right, {})[left] = False
    for (lower, upper), strict in orders.items():
        edges.setdefault(lower, {})[upper] = strict or compare_string_groups(lower, upper, relations) is False
    return edges


def _reachable_string_orders(edges, source):
    known = {source: False}
    pending = [source]
    while pending:
        lower = pending.pop()
        for upper, strict in edges.get(lower, {}).items():
            strict = strict or known[lower]
            if upper not in known or (strict and not known[upper]):
                known[upper] = strict
                pending.append(upper)
    return known


def _reverse_string_order_edges(edges):
    reverse = {}
    for lower, successors in edges.items():
        for upper, strict in successors.items():
            reverse.setdefault(upper, {})[lower] = strict
    return reverse


def _related_string_orders(key, edges, relations):
    return {peer: strict or compare_string_groups(key, peer, relations) is False
            for peer, strict in _reachable_string_orders(edges, key).items() if peer != key}


def related_string_orders(key, orders, relations):
    """Return cells proved before and after key, with strictness for each path."""
    edges = _string_order_edges(orders, relations)
    return (_related_string_orders(key, _reverse_string_order_edges(edges), relations),
            _related_string_orders(key, edges, relations))


def string_order_component(key, orders, relations):
    """Return the directed edges in key's connected component."""
    edges = _string_order_edges(orders, relations)
    reverse = _reverse_string_order_edges(edges)
    component = {}
    pending = [key]
    while pending:
        peer = pending.pop()
        if peer in component:
            continue
        successors = edges.get(peer, {})
        component[peer] = successors.copy()
        pending.extend(successors)
        pending.extend(reverse.get(peer, {}))

    # A separate inequality can make a chain of inclusive comparisons strict.
    for peer, strict in _related_string_orders(key, edges, relations).items():
        if strict:
            component[key][peer] = True
    for peer, strict in _related_string_orders(key, reverse, relations).items():
        if strict:
            component[peer][key] = True
    return component


def _string_order_proof(orders, relations):
    edges = _string_order_edges(orders, relations)

    @cache
    def reachable(source):
        return _reachable_string_orders(edges, source)

    def prove(left, right):
        strict = reachable(left).get(right)
        if strict is False and compare_string_groups(left, right, relations) is False:
            return True
        return strict

    return prove


def possible_string_orders(left, right, orders, relations):
    """Return the feasible comparison signs using the currently proven edges."""
    prove = _string_order_proof(orders, relations) if orders else None
    return _string_order_signs(left, right, relations, prove)


def _string_order_signs(left, right, relations, prove):
    equal = compare_string_groups(left, right, relations)
    possible = {0} if equal is True else {-1, 1} if equal is False else {-1, 0, 1}
    if prove is not None:
        for lower, upper, sign in ((left, right, -1), (right, left, 1)):
            strict = prove(lower, upper)
            if strict is not None:
                possible.intersection_update({sign} if strict else {sign, 0})
    return possible


def string_equality_proof(orders, relations, widths):
    """Find equal cells, including cells in a cycle of inclusive comparisons."""
    groups = {}
    edges = _string_order_edges({}, relations) if orders else {}
    for (lower, upper), strict in orders.items():
        if not strict:
            edges.setdefault(lower, {})[upper] = False
    reverse = _reverse_string_order_edges(edges)

    def group(key):
        if key not in groups:
            if key in edges and key in reverse:
                peers = _reachable_string_orders(edges, key).keys() & _reachable_string_orders(reverse, key).keys()
                limits = (relation.capacity for pair, relation in relations.items() if relation.equal and pair <= peers)
                capacity = min(limits, default=254)
            else:
                peers, capacity = equal_string_group(key, relations)
            capacity = min(capacity, min(widths.get(peer, 254) for peer in peers))
            groups.update(dict.fromkeys(peers, (peers, capacity)))
        return groups[key]

    return group


def detach_string_comparisons(written, peers, relations, orders, widths, limit):
    """Keep proofs between unchanged cells when their supporting cells change."""
    retained_relations = {pair: relation for pair, relation in relations.items() if pair.isdisjoint(written)}
    retained_orders = {pair: strict for pair, strict in orders.items() if all(key not in written for key in pair)}
    survivors = sorted(peers - written, key=repr)
    if len(survivors) < 2:
        return retained_relations, retained_orders

    before = _string_order_proof(orders, relations) if orders else None
    before_group = string_equality_proof(orders, relations, widths)
    after = _string_order_proof(retained_orders, retained_relations) if retained_orders else None
    after_group = string_equality_proof(retained_orders, retained_relations, widths)
    for left, right in combinations(survivors, 2):
        known = _string_order_signs(left, right, relations, before)
        if not known or len(known) == 3:
            continue
        remaining = _string_order_signs(left, right, retained_relations, after)
        pair = frozenset((left, right))
        added = False
        if pair in retained_relations or len(retained_relations) < limit:
            if known == {0}:
                capacity = min(before_group(left)[1], before_group(right)[1])
                retained_capacity = min(after_group(left)[1], after_group(right)[1])
                if remaining != {0} or capacity < retained_capacity:
                    retained_relations[pair] = StringRelation(True, capacity)
                    added = True
            elif 0 not in known and 0 in remaining:
                retained_relations[pair] = StringRelation(False, 254)
                added = True

        if known != {0} and not remaining <= known:
            direction = (left, right) if known <= {-1, 0} else (right, left) if known <= {0, 1} else None
            if direction is not None and (direction in retained_orders or len(retained_orders) < limit):
                retained_orders[direction] = 0 not in known
                added = True
        if added:
            after = _string_order_proof(retained_orders, retained_relations) if retained_orders else None
            after_group = string_equality_proof(retained_orders, retained_relations, widths)
    return retained_relations, retained_orders


def merge_string_orders(paths, limit):
    """Keep the weakest common order proved by all continuing paths."""
    paths = tuple(paths)
    first, first_relations, _, _ = paths[0]
    if not any(orders for orders, _, _, _ in paths):
        return {}
    if all(orders == first and relations == first_relations for orders, relations, _, _ in paths[1:]):
        return first.copy()

    endpoints = [set().union(*orders, *relations) for orders, relations, _, _ in paths]
    eligible = set().union(*endpoints)
    for keys, (_, _, constants, defined) in zip(endpoints, paths, strict=True):
        eligible = {key for key in eligible & defined if key in keys or type(constants.get(key)) is str}
    if len(eligible) < 2:
        return {}

    shared = (pair for pair in first if all(pair in orders for orders, _, _, _ in paths[1:]))
    direct = (pair for orders, _, _, _ in paths for pair in orders)
    implied = (pair for keys in endpoints for pair in permutations(sorted(keys & eligible, key=repr), 2))
    proofs = [(_string_order_proof(orders, relations), constants) for orders, relations, constants, _ in paths]
    seen, merged = set(), {}
    for pair in chain(shared, direct, implied):
        if pair in seen:
            continue
        seen.add(pair)
        lower, upper = pair
        if lower not in eligible or upper not in eligible:
            continue
        strict = True
        for prove, constants in proofs:
            result = prove(lower, upper)
            left, right = constants.get(lower), constants.get(upper)
            if type(left) is str and type(right) is str and left <= right:
                result = result is True or left < right
            if result is None:
                break
            strict = strict and result
        else:
            merged[pair] = strict
            if len(merged) == limit:
                break
    return merged
