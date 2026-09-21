from heapq import heappop, heappush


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
        time, vertex = heappop(queue)
        if distances[vertex] != time:
            continue
        if vertex == target:
            return time

        for edge in adjacency[vertex]:
            duration = edge['duration']
            best_arrival = None
            for opening, closing in edge['windows']:
                departure = max(time, opening)
                arrival = departure + duration
                if departure < closing and arrival <= closing:
                    if best_arrival is None or arrival < best_arrival:
                        best_arrival = arrival
                    if departure == time:
                        break

            if best_arrival is None:
                continue
            neighbor = edge['v']
            previous = distances[neighbor]
            if previous is None or best_arrival < previous:
                distances[neighbor] = best_arrival
                heappush(queue, (best_arrival, neighbor))

    return None
