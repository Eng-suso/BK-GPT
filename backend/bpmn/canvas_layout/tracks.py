"""Rows inside a lane: the main path stays on one straight track, branches step aside.

Reference models (BPMN 2.0 by Example, OMG) keep the path a case usually takes
on one horizontal line and draw every alternative branch on a row of its own
beside it. A branch is a chain: a node and the successor it continues into
(the one with the longest way still ahead, then the default flow), and so on.
Each chain takes one whole row for the columns it spans, so two branches never
share a row where they overlap - which is what tangled flows across each
other when rows were handed out one column at a time. Branches are placed in
the order their flows leave the split, stacked on free rows below first, then
above.
"""
from .policy import local_name, tag

# Branches stack below the line they leave, as far as rows are free, and only
# then above it.
_BELOW_THEN_ABOVE = (*range(1, 13), *range(-1, -13, -1))


def assign_tracks(process, nodes, ranks, feedback, owner) -> dict[str, int]:
    """Track (row offset from the lane's main line) of every node that is not a boundary event."""
    flows = process.findall(tag("sequenceFlow"))
    position = {flow.get("id", ""): index for index, flow in enumerate(flows)}
    children: dict[str, list[tuple[str, str]]] = {node_id: [] for node_id in nodes}
    for flow in flows:
        source, target = flow.get("sourceRef"), flow.get("targetRef")
        if flow.get("id") not in feedback and source in nodes and target in nodes:
            children[source].append((target, flow.get("id", "")))
    for node_id, node in nodes.items():
        host = node.get("attachedToRef")
        if local_name(node) == "boundaryEvent" and host in children:
            children[host].append((node_id, ""))

    ahead: dict[str, int] = {}
    for node_id in sorted(nodes, key=lambda i: -ranks[i]):
        ahead[node_id] = max((ahead.get(target, 0) + 1 for target, _ in children[node_id]), default=0)

    def ordinary(node_id: str) -> list[tuple[str, str]]:
        return [(t, f) for t, f in children[node_id] if local_name(nodes[t]) != "boundaryEvent"]

    def main_child(node_id: str) -> str | None:
        default = nodes[node_id].get("default")
        best = min(
            ordinary(node_id),
            key=lambda pair: (-ahead[pair[0]], pair[1] != default, position.get(pair[1], 0)),
            default=None,
        )
        return best[0] if best else None

    mains = {node_id: main_child(node_id) for node_id in nodes}
    parents: dict[str, list[str]] = {node_id: [] for node_id in nodes}
    for source, pairs in children.items():
        for target, _ in pairs:
            parents[target].append(source)

    # Chains: follow each node into the successor it continues, inside its lane.
    order = sorted((i for i in nodes if local_name(nodes[i]) != "boundaryEvent"), key=lambda i: (ranks[i], i))
    chain_of: dict[str, int] = {}
    chains: list[list[str]] = []
    for node_id in order:
        if node_id in chain_of:
            continue
        chain = [node_id]
        current = node_id
        while True:
            nxt = mains.get(current)
            if nxt is None or nxt in chain_of or nxt in chain or owner.get(nxt) != owner.get(node_id):
                break
            # A node several branches flow into continues the one drawn first.
            chain.append(nxt)
            current = nxt
        for member in chain:
            chain_of[member] = len(chains)
        chains.append(chain)

    # Depth first, as a person draws: a branch and the branches nested in it
    # are placed before its sibling, so they sit next to it and the sibling
    # steps further out - not the other way round.
    discovery: dict[str, int] = {}
    starts = sorted((i for i in order if not any(p in nodes for p in parents[i])), key=lambda i: (ranks[i], i))
    for root in starts + order:
        stack = [root]
        while stack:
            current = stack.pop()
            if current in discovery:
                continue
            discovery[current] = len(discovery)
            following = sorted(
                ordinary(current),
                key=lambda pair: (pair[0] != mains.get(current), position.get(pair[1], 0)),
            )
            stack.extend(target for target, _ in reversed(following) if target not in discovery)

    tracks: dict[str, int] = {}
    # Rows already used, per lane: (track, first rank, last rank).
    used: dict[str | None, list[tuple[int, int, int]]] = {}
    for chain in sorted(chains, key=lambda c: (discovery.get(c[0], len(discovery)), c[0])):
        head, band = chain[0], owner.get(chain[0])
        lo, hi = min(ranks[n] for n in chain), max(ranks[n] for n in chain)
        # The row stays taken until the flow out of the chain turns into its
        # target's column: a branch of one task still runs along its row to the
        # join four columns on. A target in another lane is reached by leaving
        # the lane, not along the row.
        tail_targets = [ranks[t] for t, _ in ordinary(chain[-1]) if t not in chain and owner.get(t) == band]
        if tail_targets:
            hi = max(hi, max(tail_targets) - 1)
        placed = [p for p in parents[head] if p in tracks]
        same_lane = [p for p in placed if owner.get(p) == band]
        if same_lane:
            anchor = max(same_lane, key=lambda i: (ranks[i], i))
            desired = tracks[anchor]
            # The anchor's row goes on with this chain when it is the path the
            # anchor continues, or when that path leaves the lane: what stays
            # in the lane then carries the lane's line.
            main = mains.get(anchor)
            continues = main == head or (main is not None and owner.get(main) != band)
            steps = (0, *_BELOW_THEN_ABOVE) if continues else _BELOW_THEN_ABOVE
        else:
            desired, steps = 0, (0, 1, -1, 2, -2, 3, -3, 4, -4)

        track = next((desired + step for step in steps if _row_is_free(used.get(band, []), desired + step, lo, hi)), None)
        if track is None:
            track = max((t for t, _, _ in used.get(band, [])), default=0) + 1
        used.setdefault(band, []).append((track, lo, hi))
        for member in chain:
            tracks[member] = track
    for node_id, node in nodes.items():
        if local_name(node) == "boundaryEvent":
            tracks[node_id] = tracks.get(node.get("attachedToRef"), 0)
    return tracks


def _row_is_free(used: list[tuple[int, int, int]], track: int, lo: int, hi: int) -> bool:
    """No chain already on `track` spans any column between `lo` and `hi`."""
    return all(not (lo <= other_hi and other_lo <= hi) for row, other_lo, other_hi in used if row == track)
