def choose(jobs, capacity):
    n = len(jobs)
    ids = [job["id"] for job in jobs]
    index = {job_id: i for i, job_id in enumerate(ids)}

    dependency_masks = []
    invalid = []
    for job in jobs:
        mask = 0
        missing = False
        for required_id in job["requires"]:
            required_index = index.get(required_id)
            if required_index is None:
                missing = True
            else:
                mask |= 1 << required_index
        dependency_masks.append(mask)
        invalid.append(missing)

    profits = [job["profit"] for job in jobs]
    best_profit = None
    best_ids = None

    for selected in range(1 << n):
        feasible = True
        total_profit = 0
        events = []
        selected_ids = []

        for i, job in enumerate(jobs):
            bit = 1 << i
            if not selected & bit:
                continue

            if invalid[i] or (selected & dependency_masks[i]) != dependency_masks[i]:
                feasible = False
                break

            total_profit += profits[i]
            selected_ids.append(ids[i])

            start = job["start"]
            end = job["end"]
            if start != end:
                demand = job["demand"]
                events.append((start, demand))
                events.append((end, -demand))

        if not feasible:
            continue

        events.sort()
        usage = 0
        previous_time = None
        delta = 0
        for time, change in events:
            if previous_time is None:
                previous_time = time
                delta = change
            elif time == previous_time:
                delta += change
            else:
                usage += delta
                if usage > capacity:
                    feasible = False
                    break
                previous_time = time
                delta = change

        if feasible and previous_time is not None:
            usage += delta
            if usage > capacity:
                feasible = False

        if not feasible:
            continue

        candidate_ids = tuple(sorted(selected_ids))
        if (
            best_profit is None
            or total_profit > best_profit
            or (total_profit == best_profit and candidate_ids < best_ids)
        ):
            best_profit = total_profit
            best_ids = candidate_ids

    return list(best_ids) if best_ids is not None else []