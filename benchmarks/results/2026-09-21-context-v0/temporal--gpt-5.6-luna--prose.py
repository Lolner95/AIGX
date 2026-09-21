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
        if arrival != distances[vertex]:
            continue
        if vertex == target:
            return arrival

        for edge in adjacency[vertex]:
            duration = edge['duration']
            best_departure = None

            for window in edge['windows']:
                open_time, close_time = window
                departure = max(arrival, open_time)
                if departure < close_time and departure + duration <= close_time:
                    if best_departure is None or departure < best_departure:
                        best_departure = departure

            if best_departure is None:
                continue

            next_vertex = edge['v']
            next_arrival = best_departure + duration
            if distances[next_vertex] is None or next_arrival < distances[next_vertex]:
                distances[next_vertex] = next_arrival
                heapq.heappush(queue, (next_arrival, next_vertex))

    return None
