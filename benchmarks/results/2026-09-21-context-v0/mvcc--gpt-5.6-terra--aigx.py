import copy


def run(initial, commands):
    data = copy.deepcopy(initial)
    versions = {key: 0 for key in data}
    clock = 0
    transactions = {}
    deleted = object()
    results = []

    for command in commands:
        op = command['op']
        txid = command['id']

        if op == 'begin':
            if txid in transactions:
                results.append({'error': 'active'})
            else:
                transactions[txid] = {
                    'snapshot': copy.deepcopy(data),
                    'versions': versions.copy(),
                    'reads': set(),
                    'scans': set(),
                    'writes': {},
                }
                results.append({'ok': True})
            continue

        tx = transactions.get(txid)
        if tx is None:
            results.append({'error': 'missing'})
            continue

        if op == 'get':
            key = command['key']
            tx['reads'].add(key)
            value = tx['writes'].get(key, tx['snapshot'].get(key, deleted))
            results.append({'value': None if value is deleted else copy.deepcopy(value)})
        elif op == 'scan':
            prefix = command['prefix']
            tx['scans'].add(prefix)
            view = {
                key: copy.deepcopy(value)
                for key, value in tx['snapshot'].items()
                if key.startswith(prefix)
            }
            for key, value in tx['writes'].items():
                if key.startswith(prefix):
                    if value is deleted:
                        view.pop(key, None)
                    else:
                        view[key] = copy.deepcopy(value)
            results.append(view)
        elif op == 'put':
            tx['writes'][command['key']] = copy.deepcopy(command['value'])
            results.append({'ok': True})
        elif op == 'delete':
            tx['writes'][command['key']] = deleted
            results.append({'ok': True})
        elif op == 'abort':
            del transactions[txid]
            results.append({'ok': True})
        elif op == 'commit':
            dependencies = set(tx['reads']) | set(tx['writes'])
            conflict = any(
                versions.get(key, 0) != tx['versions'].get(key, 0)
                for key in dependencies
            )
            if not conflict:
                for prefix in tx['scans']:
                    relevant = set(versions) | set(tx['versions'])
                    if any(
                        key.startswith(prefix)
                        and versions.get(key, 0) != tx['versions'].get(key, 0)
                        for key in relevant
                    ):
                        conflict = True
                        break
            del transactions[txid]
            if conflict:
                results.append({'error': 'conflict'})
            else:
                if tx['writes']:
                    clock += 1
                    for key, value in tx['writes'].items():
                        if value is deleted:
                            data.pop(key, None)
                        else:
                            data[key] = copy.deepcopy(value)
                        versions[key] = clock
                results.append({'ok': True})

    return {'results': results, 'values': copy.deepcopy(data)}
