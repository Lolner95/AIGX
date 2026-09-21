def run(initial, commands):
    balances = dict(initial)
    successful = {}
    results = []

    for command in commands:
        if command['op'] == 'balance':
            account = command['account']
            if not isinstance(account, str) or account not in balances:
                results.append({'error': 'account'})
            else:
                results.append(balances[account])
            continue

        amount = command['amount']
        src = command['src']
        dst = command['dst']
        transfer_id = command['id']

        if type(amount) is not int or amount <= 0:
            results.append({'error': 'amount'})
            continue
        if (not isinstance(src, str) or not isinstance(dst, str)
                or src not in balances or dst not in balances):
            results.append({'error': 'account'})
            continue
        if not isinstance(transfer_id, str) or not transfer_id:
            results.append({'error': 'id'})
            continue

        transfer = (src, dst, amount)
        if transfer_id in successful:
            if successful[transfer_id] == transfer:
                results.append({'ok': True})
            else:
                results.append({'error': 'conflict'})
            continue

        if balances[src] < amount:
            results.append({'error': 'funds'})
            continue

        if src != dst:
            balances[src] -= amount
            balances[dst] += amount
        successful[transfer_id] = transfer
        results.append({'ok': True})

    return {'results': results, 'balances': balances}
