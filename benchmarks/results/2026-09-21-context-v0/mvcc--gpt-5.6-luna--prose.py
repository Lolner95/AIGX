import copy

_DELETE = object()


def run(initial, commands):
    committed = copy.deepcopy(initial)
    versions = {key: 0 for key in committed}
    global_version = 0
    active = {}
    results = []

    for command in commands:
        op = command['op']
        transaction_id = command['id']

        if op == 'begin':
            if transaction_id in active:
                results.append({'error': 'active'})
                continue
            active[transaction_id] = {
                'snapshot': copy.deepcopy(committed),
                'base_versions': versions.copy(),
                'writes': {},
                'reads': set(),
                'scans': [],
            }
            results.append({'ok': True})
            continue

        transaction = active.get(transaction_id)
        if transaction is None:
            results.append({'error': 'missing'})
            continue

        if op == 'get':
            key = command['key']
            transaction['reads'].add(key)
            if key in transaction['writes']:
                value = transaction['writes'][key]
                results.append({'value': None if value is _DELETE else copy.deepcopy(value)})
            else:
                results.append({'value': copy.deepcopy(transaction['snapshot'].get(key))})

        elif op == 'scan':
            prefix = command['prefix']
            transaction['scans'].append(prefix)
            scanned = {}
            for key, value in transaction['snapshot'].items():
                if key.startswith(prefix):
                    scanned[key] = copy.deepcopy(value)
            for key, value in transaction['writes'].items():
                if key.startswith(prefix):
                    if value is _DELETE:
                        scanned.pop(key, None)
                    else:
                        scanned[key] = copy.deepcopy(value)
            results.append(scanned)

        elif op == 'put':
            transaction['writes'][command['key']] = copy.deepcopy(command['value'])
            results.append({'ok': True})

        elif op == 'delete':
            transaction['writes'][command['key']] = _DELETE
            results.append({'ok': True})

        elif op == 'abort':
            del active[transaction_id]
            results.append({'ok': True})

        elif op == 'commit':
            base_versions = transaction['base_versions']
            conflict = False

            for key in transaction['reads'] | set(transaction['writes']):
                if versions.get(key, 0) != base_versions.get(key, 0):
                    conflict = True
                    break

            if not conflict:
                for prefix in transaction['scans']:
                    for key in set(versions) | set(base_versions):
                        if key.startswith(prefix) and versions.get(key, 0) != base_versions.get(key, 0):
                            conflict = True
                            break
                    if conflict:
                        break

            del active[transaction_id]
            if conflict:
                results.append({'error': 'conflict'})
                continue

            if transaction['writes']:
                global_version += 1
                for key, value in transaction['writes'].items():
                    versions[key] = global_version
                    if value is _DELETE:
                        committed.pop(key, None)
                    else:
                        committed[key] = copy.deepcopy(value)

            results.append({'ok': True})

        else:
            results.append({'error': 'missing'})

    return {'results': results, 'values': copy.deepcopy(committed)}