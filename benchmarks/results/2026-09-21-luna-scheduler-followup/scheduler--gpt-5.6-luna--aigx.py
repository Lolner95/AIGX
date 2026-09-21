def choose(jobs, capacity):
    n = len(jobs)
    ids = [job["id"] for job in jobs]
    index = {job_id: i for i, job_id in enumerate(ids)}
    profits = [job["profit"] for job in jobs]
    starts = [job["start"] for job in jobs]
    ends = [job["end"] for job in jobs]
    demands = [job["demand"] for job in jobs]

    required = []
    invalid = 0
    for i, job in enumerate(jobs):
        mask = 0
        missing = False
        for dependency in job["requires"]:
            dependency_index = index.get(dependency)
            if dependency_index is None:
                missing = True
            else:
                mask |= 1 << dependency_index
        required.append(mask)
        if missing:
            invalid |= 1 << i

    best_profit = 0
    best_ids = ()

    for selection in range(1, 1 << n):
        if selection & invalid:
            continue

        total_profit = 0
        selected_ids = []
        events = []
        feasible = True
        remaining = selection

        while remaining:
            bit = remaining & -remaining
            i = bit.bit_length() - 1
            if required[i] & selection != required[i]:
                feasible = False
                break

            total_profit += profits[i]
            selected_ids.append(ids[i])
            if starts[i] < ends[i]:
                events.append((starts[i], 1, demands[i]))
                events.append((ends[i], 0, demands[i]))
            remaining -= bit

        if not feasible:
            continue

        usage = 0
        for _, event_type, demand in sorted(events):
            if event_type == 0:
                usage -= demand
            else:
                usage += demand
                if usage > capacity:
                    feasible = False
                    break

        if not feasible:
            continue

        candidate_ids = tuple(sorted(selected_ids))
        if total_profit > best_profit or (
            total_profit == best_profit and candidate_ids < best_ids
        ):
            best_profit = total_profit
            best_ids = candidate_ids

    return list(best_ids)
