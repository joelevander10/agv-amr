"""Turn a traffic Grant into VDA 5050 base / horizon: which nodes and edges of an order are released.

The order carries every node of the job route; the traffic manager decides how far the AGV may
drive (`Grant.until`, metres along the route). A node is released when it lies at or before
`until`; an edge is released when both of its nodes are. The AGV drives the released base and
stops at its last released node; the rest is horizon. Each time the release grows, the main
station sends the same orderId with orderUpdateId + 1 (VDA 5050 order update).

AGV side (amr_station/vda_order.py, gvievo-ce on 2026-12-04): today it refuses orderUpdateId != 0
and treats every node as released. Both must change before this is used on a vehicle.
"""

from __future__ import annotations

EPS = 1e-6


def released_count(node_s: list[float], until: float) -> int:
    """How many nodes, from the start, lie at or before `until`. node_s must be ascending."""
    n = 0
    for s in node_s:
        if s <= until + EPS:
            n += 1
        else:
            break
    return n


def apply_release(order: dict, node_s: list[float], until: float) -> tuple[dict, bool]:
    """A copy of `order` with `released` set from `until`, and whether anything new was released.

    Releases never shrink: VDA 5050 does not allow taking back a released node.
    """
    nodes, edges = order["nodes"], order["edges"]
    if len(node_s) != len(nodes):
        raise ValueError(f"{len(node_s)} node positions for {len(nodes)} nodes")
    already = sum(1 for n in nodes if n.get("released"))
    n_rel = max(released_count(node_s, until), already, 1)  # the first node is always base
    out = dict(order)
    out["nodes"] = [dict(n, released=i < n_rel) for i, n in enumerate(nodes)]
    out["edges"] = [dict(e, released=i + 1 < n_rel) for i, e in enumerate(edges)]
    changed = n_rel > already
    if changed and already:
        out["orderUpdateId"] = int(order.get("orderUpdateId", 0)) + 1
    return out, changed
