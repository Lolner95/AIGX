def run(initial, commands):
    balances = dict(initial)
    successful = {}
    results = []

    for command in commands:
        if command.get('op') == 'balance':
            account = command.get('account')
            if isinstance(account, str) and account in balances:
                results.append(balances[account])
            else:
                results.append({'error': 'account'})
            continue

        amount = command.get('amount')
        if not isinstance(amount, int) or isinstance(amount, bool) or amount <= 0:
            results.append({'error': 'amount'})
            continue

        src = command.get('src')
        dst = command.get('dst')
        if (
            not isinstance(src, str)
            or not isinstance(dst, str)
            or src not in balances
            or dst not in balances
        ):
            results.append({'error': 'account'})
            continue

        transfer_id = command.get('id')
        if not isinstance(transfer_id, str) or not transfer_id:
            results.append({'error': 'id'})
            continue

        transfer = (src, dst, amount)
        previous = successful.get(transfer_id)
        if previous is not None:
            if previous == transfer:
                results.append({'ok': True})
            else:
                results.append({'error': 'conflict'})
            continue

        if balances[src] < amount:
            results.append({'error': 'funds'})
            continue

        balances[src] -= amount
        balances[dst] += amount
        successful[transfer_id] = transfer
        results.append({'ok': True})

    return {'results': results, 'balances': balances}
