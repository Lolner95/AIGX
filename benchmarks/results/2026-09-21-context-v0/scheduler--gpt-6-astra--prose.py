def choose(jobs, capacity):
    """Return the lexicographically smallest optimal dependency-closed subset."""
    ordered = sorted(jobs, key=lambda job: job['id'])
    n = len(ordered)
    indices = {job['id']: i for i, job in enumerate(ordered)}

    requirements = []
    impossible = []
    for job in ordered:
        mask = 0
        missing = False
        for dependency in job['requires']:
            if dependency not in indices:
                missing = True
            else:
                mask |= 1 << indices[dependency]
        requirements.append(mask)
        impossible.append(missing)

    # Loads are constant between consecutive distinct endpoints.
    times = sorted({t for job in ordered for t in (job['start'], job['end'])})
    positions = {t: i for i, t in enumerate(times)}
    spans = [range(positions[job['start']], positions[job['end']])
             for job in ordered]
    loads = [0] * max(0, len(times) - 1)

    # An optimistic profit bound; negative-profit prerequisites remain allowed.
    remaining_positive = [0] * (n + 1)
    for i in range(n - 1, -1, -1):
        remaining_positive[i] = (remaining_positive[i + 1]
                                 + max(0, ordered[i]['profit']))

    best_profit = 0
    best_ids = ()
    chosen = []

    def search(i, selected, required, profit):
        nonlocal best_profit, best_ids
        if profit + remaining_positive[i] < best_profit:
            return
        if i == n:
            if required & ~selected:
                return
            candidate = tuple(chosen)
            if (profit > best_profit
                    or (profit == best_profit and candidate < best_ids)):
                best_profit = profit
                best_ids = candidate
            return

        bit = 1 << i
        if not (required & bit):
            search(i + 1, selected, required, profit)

        if impossible[i]:
            return
        excluded = (bit - 1) & ~selected
        if requirements[i] & excluded:
            return

        job = ordered[i]
        demand = job['demand']
        span = spans[i]
        if any(loads[k] + demand > capacity for k in span):
            return

        for k in span:
            loads[k] += demand
        chosen.append(job['id'])
        search(i + 1, selected | bit, required | requirements[i],
               profit + job['profit'])
        chosen.pop()
        for k in span:
            loads[k] -= demand

    search(0, 0, 0, 0)
    return list(best_ids)
