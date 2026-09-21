from heapq import heappop, heappush


def earliest(n, edges, source, target, start):
    """Return the earliest arrival time, or None if target is unreachable."""
    if source == target:
        return start

    adjacency = [[] for _ in range(n)]
    for edge in edges:
        adjacency[edge['u']].append(
            (edge['v'], edge['duration'], edge['windows'])
        )

    distance = [None] * n
    distance[source] = start
    queue = [(start, source)]

    while queue:
        time, u = heappop(queue)
        if distance[u] != time:
            continue
        if u == target:
            return time

        for v, duration, windows in adjacency[u]:
            best = None
            for opened, closed in windows:
                departure = max(time, opened)
                arrival = departure + duration
                if departure < closed and arrival <= closed:
                    if best is None or arrival < best:
                        best = arrival
                    if best == time + duration:
                        break

            if best is not None and (
                distance[v] is None or best < distance[v]
            ):
                distance[v] = best
                heappush(queue, (best, v))

    return None
