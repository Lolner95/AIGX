import heapq


def earliest(n, edges, source, target, start):
    if source == target:
        return start

    outgoing = [[] for _ in range(n)]
    for edge in edges:
        outgoing[edge['u']].append(edge)

    distances = [None] * n
    distances[source] = start
    queue = [(start, source)]

    while queue:
        arrival, vertex = heapq.heappop(queue)
        if distances[vertex] != arrival:
            continue
        if vertex == target:
            return arrival

        for edge in outgoing[vertex]:
            duration = edge['duration']
            best = None
            for window in edge['windows']:
                opening, closing = window
                departure = max(arrival, opening)
                if departure < closing and departure + duration <= closing:
                    candidate = departure + duration
                    if best is None or candidate < best:
                        best = candidate

            if best is not None:
                destination = edge['v']
                if distances[destination] is None or best < distances[destination]:
                    distances[destination] = best
                    heapq.heappush(queue, (best, destination))

    return None