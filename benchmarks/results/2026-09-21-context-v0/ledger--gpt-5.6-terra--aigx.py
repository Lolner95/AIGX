def run(initial, commands):
    balances = dict(initial)
    results = []
    successful = {}

    for command in commands:
        if command.get('op') == 'balance':
            account = command.get('account')
            if not isinstance(account, str) or account not in balances:
                results.append({'error': 'account'})
            else:
                results.append(balances[account])
            continue

        amount = command.get('amount')
        if type(amount) is not int or amount <= 0:
            results.append({'error': 'amount'})
            continue

        src = command.get('src')
        dst = command.get('dst')
        if (not isinstance(src, str) or not isinstance(dst, str) or
                src not in balances or dst not in balances):
            results.append({'error': 'account'})
            continue

        transfer_id = command.get('id')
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
