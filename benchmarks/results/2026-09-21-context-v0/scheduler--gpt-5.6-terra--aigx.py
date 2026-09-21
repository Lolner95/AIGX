def choose(jobs, capacity):
    """Return the lexicographically first maximum-profit feasible job set."""
    ids = [job["id"] for job in jobs]
    index = {job_id: i for i, job_id in enumerate(ids)}
    count = len(jobs)

    required_masks = [0] * count
    impossible = [False] * count
    for i, job in enumerate(jobs):
        mask = 0
        for required_id in job["requires"]:
            required_index = index.get(required_id)
            if required_index is None:
                impossible[i] = True
            else:
                mask |= 1 << required_index
        required_masks[i] = mask

    best_profit = 0
    best_ids = ()

    for selected in range(1 << count):
        profit = 0
        events = {}
        valid = True

        for i, job in enumerate(jobs):
            if not (selected & (1 << i)):
                continue
            if impossible[i] or (required_masks[i] & ~selected):
                valid = False
                break

            profit += job["profit"]
            if job["start"] != job["end"]:
                start = job["start"]
                end = job["end"]
                demand = job["demand"]
                events[start] = events.get(start, 0) + demand
                events[end] = events.get(end, 0) - demand

        if not valid:
            continue

        usage = 0
        for time in sorted(events):
            usage += events[time]
            if usage > capacity:
                valid = False
                break

        if not valid:
            continue

        chosen_ids = tuple(sorted(ids[i] for i in range(count) if selected & (1 << i)))
        if profit > best_profit or (profit == best_profit and chosen_ids < best_ids):
            best_profit = profit
            best_ids = chosen_ids

    return list(best_ids)
