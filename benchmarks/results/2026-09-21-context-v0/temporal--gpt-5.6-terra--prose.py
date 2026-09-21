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
        time, u = heapq.heappop(queue)
        if time != best[u]:
            continue
        if u == target:
            return time

        for edge in adjacency[u]:
            duration = edge['duration']
            departure = None
            for open_time, close_time in edge['windows']:
                candidate = max(time, open_time)
                if candidate < close_time and candidate + duration <= close_time:
                    if departure is None or candidate < departure:
                        departure = candidate

            if departure is None:
                continue

            arrival = departure + duration
            v = edge['v']
            if best[v] is None or arrival < best[v]:
                best[v] = arrival
                heapq.heappush(queue, (arrival, v))

    return None
