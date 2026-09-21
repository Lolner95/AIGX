from copy import deepcopy


def run(initial, commands):
    values = deepcopy(initial)
    versions = {key: 0 for key in values}
    current_version = 0
    transactions = {}
    results = []
    deleted = object()

    for command in commands:
        op = command['op']
        transaction_id = command['id']

        if op == 'begin':
            if transaction_id in transactions:
                results.append({'error': 'active'})
            else:
                transactions[transaction_id] = {
                    'snapshot': deepcopy(values),
                    'versions': versions.copy(),
                    'reads': set(),
                    'prefixes': set(),
                    'writes': {},
                }
                results.append({'ok': True})
            continue

        if transaction_id not in transactions:
            results.append({'error': 'missing'})
            continue

        transaction = transactions[transaction_id]
        snapshot = transaction['snapshot']
        writes = transaction['writes']

        if op == 'get':
            key = command['key']
            transaction['reads'].add(key)
            value = writes[key] if key in writes else snapshot.get(key)
            results.append({'value': None if value is deleted else deepcopy(value)})

        elif op == 'scan':
            prefix = command['prefix']
            transaction['prefixes'].add(prefix)
            matching = {
                key: value for key, value in snapshot.items()
                if key.startswith(prefix)
            }
            for key, value in writes.items():
                if key.startswith(prefix):
                    if value is deleted:
                        matching.pop(key, None)
                    else:
                        matching[key] = value
            results.append(deepcopy(matching))

        elif op == 'put':
            writes[command['key']] = deepcopy(command['value'])
            results.append({'ok': True})

        elif op == 'delete':
            writes[command['key']] = deleted
            results.append({'ok': True})

        elif op == 'abort':
            del transactions[transaction_id]
            results.append({'ok': True})

        elif op == 'commit':
            del transactions[transaction_id]
            snapshot_versions = transaction['versions']
            dependencies = transaction['reads'] | set(writes)
            conflict = any(
                versions.get(key, 0) != snapshot_versions.get(key, 0)
                for key in dependencies
            )
            if not conflict and transaction['prefixes']:
                conflict = any(
                    version != snapshot_versions.get(key, 0)
                    and any(key.startswith(prefix) for prefix in transaction['prefixes'])
                    for key, version in versions.items()
                )

            if conflict:
                results.append({'error': 'conflict'})
                continue

            if writes:
                current_version += 1
                for key, value in writes.items():
                    if value is deleted:
                        values.pop(key, None)
                    else:
                        values[key] = deepcopy(value)
                    versions[key] = current_version
            results.append({'ok': True})

        else:
            raise ValueError('Unknown operation: ' + op)

    return {'results': results, 'values': deepcopy(values)}
