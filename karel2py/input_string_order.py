"""Bounded relative order proofs between stable STRING cells."""

from functools import cache
from itertools import chain, permutations

from .input_string_relations import compare_string_groups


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
    equal = compare_string_groups(left, right, relations)
    possible = {0} if equal is True else {-1, 1} if equal is False else {-1, 0, 1}
    if orders:
        prove = _string_order_proof(orders, relations)
        for lower, upper, sign in ((left, right, -1), (right, left, 1)):
            strict = prove(lower, upper)
            if strict is not None:
                possible.intersection_update({sign} if strict else {sign, 0})
    return possible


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
