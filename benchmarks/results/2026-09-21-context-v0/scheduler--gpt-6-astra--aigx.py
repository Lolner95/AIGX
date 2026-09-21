def choose(jobs, capacity):
    """Return the lexicographically smallest optimal feasible selection."""
    ordered = sorted(jobs, key=lambda job: job['id'])
    n = len(ordered)
    index = {job['id']: i for i, job in enumerate(ordered)}
    ids = [job['id'] for job in ordered]
    demands = [job['demand'] for job in ordered]
    profits = [job['profit'] for job in ordered]

    required = []
    for job in ordered:
        mask = 0
        for dependency in job['requires']:
            # Bit n represents any missing dependency and cannot be selected.
            mask |= 1 << index.get(dependency, n)
        required.append(mask)

    # Usage can increase only at a nonempty interval's start. Testing
    # membership directly implements half-open intervals at shared endpoints.
    starts = {job['start'] for job in ordered
              if job['start'] < job['end']}
    active_masks = set()
    for time in starts:
        active = 0
        for i, job in enumerate(ordered):
            if job['start'] <= time < job['end']:
                active |= 1 << i
        active_masks.add(active)
    active_masks = tuple(active_masks)

    size = 1 << n
    total_demand = [0] * size
    total_profit = [0] * size
    total_required = [0] * size
    best_profit = 0
    best_ids = ()

    for mask in range(1, size):
        bit = mask & -mask
        i = bit.bit_length() - 1
        rest = mask ^ bit
        total_demand[mask] = total_demand[rest] + demands[i]
        profit = total_profit[rest] + profits[i]
        total_profit[mask] = profit
        needed = total_required[rest] | required[i]
        total_required[mask] = needed

        if profit < best_profit or needed & ~mask:
            continue
        if any(total_demand[mask & active] > capacity
               for active in active_masks):
            continue

        selected = tuple(ids[j] for j in range(n) if mask & (1 << j))
        if profit > best_profit or selected < best_ids:
            best_profit = profit
            best_ids = selected

    return list(best_ids)
