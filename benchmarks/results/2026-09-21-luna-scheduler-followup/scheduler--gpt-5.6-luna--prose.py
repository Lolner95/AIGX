def choose(jobs, capacity):
    ordered = sorted(jobs, key=lambda job: job["id"])
    n = len(ordered)
    id_to_bit = {job["id"]: 1 << i for i, job in enumerate(ordered)}

    required_masks = []
    missing = []
    for job in ordered:
        mask = 0
        has_missing = False
        for dependency in job.get("requires", []):
            bit = id_to_bit.get(dependency)
            if bit is None:
                has_missing = True
            else:
                mask |= bit
        required_masks.append(mask)
        missing.append(has_missing)

    best_profit = None
    best_ids = ()

    for selection in range(1 << n):
        feasible = True
        profit = 0
        events = []
        selected_ids = []

        for i, job in enumerate(ordered):
            bit = 1 << i
            if not selection & bit:
                continue

            if missing[i] or required_masks[i] & selection != required_masks[i]:
                feasible = False
                break

            profit += job["profit"]
            selected_ids.append(job["id"])

            start = job["start"]
            end = job["end"]
            if start < end:
                demand = job["demand"]
                events.append((start, demand))
                events.append((end, -demand))

        if not feasible:
            continue

        active = 0
        for time, delta in sorted(events):
            active += delta
            if active > capacity:
                feasible = False
                break

        if not feasible:
            continue

        ids = tuple(selected_ids)
        if best_profit is None or profit > best_profit or (profit == best_profit and ids < best_ids):
            best_profit = profit
            best_ids = ids

    return list(best_ids)
