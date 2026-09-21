import heapq


def earliest(n, edges, source, target, start):
    if source == target:
        return start

    adjacency = [[] for _ in range(n)]
    for edge in edges:
        adjacency[edge['u']].append(edge)

    distances = [None] * n
    distances[source] = start
    queue = [(start, source)]

    while queue:
        arrival, vertex = heapq.heappop(queue)
        if distances[vertex] != arrival:
            continue
        if vertex == target:
            return arrival

        for edge in adjacency[vertex]:
            best = None
            duration = edge['duration']
            for window in edge['windows']:
                departure = max(arrival, window[0])
                if departure < window[1] and departure + duration <= window[1]:
                    candidate = departure + duration
                    if best is None or candidate < best:
                        best = candidate

            if best is not None and (distances[edge['v']] is None or best < distances[edge['v']]):
                distances[edge['v']] = best
                heapq.heappush(queue, (best, edge['v']))

    return None