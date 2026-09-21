def choose(jobs, capacity):
    """Return the lexicographically smallest maximum-profit feasible job set."""
    n = len(jobs)
    index = {job["id"]: i for i, job in enumerate(jobs)}
    ids = [job["id"] for job in jobs]
    profits = [job["profit"] for job in jobs]
    requirements = []

    for job in jobs:
        mask = 0
        possible = True
        for required_id in job["requires"]:
            required_index = index.get(required_id)
            if required_index is None:
                possible = False
                break
            mask |= 1 << required_index
        requirements.append(mask if possible else None)

    best_profit = 0
    best_ids = ()

    for selected in range(1 << n):
        feasible = True
        total_profit = 0
        events = {}

        for i, job in enumerate(jobs):
            if not (selected & (1 << i)):
                continue
            required_mask = requirements[i]
            if required_mask is None or (selected & required_mask) != required_mask:
                feasible = False
                break

            total_profit += profits[i]
            start = job["start"]
            end = job["end"]
            if start != end:
                demand = job["demand"]
                events[start] = events.get(start, 0) + demand
                events[end] = events.get(end, 0) - demand

        if not feasible:
            continue

        load = 0
        for time in sorted(events):
            load += events[time]
            if load > capacity:
                feasible = False
                break

        if not feasible:
            continue

        chosen_ids = tuple(sorted(ids[i] for i in range(n) if selected & (1 << i)))
        if total_profit > best_profit or (
            total_profit == best_profit and chosen_ids < best_ids
        ):
            best_profit = total_profit
            best_ids = chosen_ids

    return list(best_ids)
