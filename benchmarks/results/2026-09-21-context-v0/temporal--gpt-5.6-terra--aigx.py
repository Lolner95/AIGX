import heapq


def earliest(n, edges, source, target, start):
    if source == target:
        return start

    adjacency = [[] for _ in range(n)]
    for edge in edges:
        adjacency[edge['u']].append(edge)

    best = [None] * n
    best[source] = start
    queue = [(start, source)]

    while queue:
        time, vertex = heapq.heappop(queue)
        if time != best[vertex]:
            continue
        if vertex == target:
            return time

        for edge in adjacency[vertex]:
            duration = edge['duration']
            arrival = None
            for opening, closing in edge['windows']:
                departure = max(time, opening)
                if departure < closing and departure + duration <= closing:
                    candidate = departure + duration
                    if arrival is None or candidate < arrival:
                        arrival = candidate

            if arrival is not None:
                neighbor = edge['v']
                if best[neighbor] is None or arrival < best[neighbor]:
                    best[neighbor] = arrival
                    heapq.heappush(queue, (arrival, neighbor))

    return None
