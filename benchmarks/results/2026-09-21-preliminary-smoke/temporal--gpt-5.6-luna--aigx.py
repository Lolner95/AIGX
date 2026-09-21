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
        if arrival != distances[vertex]:
            continue
        if vertex == target:
            return arrival

        for edge in outgoing[vertex]:
            duration = edge['duration']
            best_arrival = None

            for window in edge['windows']:
                open_time, close_time = window
                departure = max(arrival, open_time)
                if departure < close_time and departure + duration <= close_time:
                    candidate = departure + duration
                    if best_arrival is None or candidate < best_arrival:
                        best_arrival = candidate

            if best_arrival is not None:
                next_vertex = edge['v']
                if distances[next_vertex] is None or best_arrival < distances[next_vertex]:
                    distances[next_vertex] = best_arrival
                    heapq.heappush(queue, (best_arrival, next_vertex))

    return None
