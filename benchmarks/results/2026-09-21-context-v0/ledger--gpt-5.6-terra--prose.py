def run(initial, commands):
    balances = dict(initial)
    successful = {}
    results = []

    for command in commands:
        op = command.get('op')

        if op == 'balance':
            account = command.get('account')
            if type(account) is str and account in balances:
                results.append(balances[account])
            else:
                results.append({'error': 'account'})
            continue

        if op == 'transfer':
            transfer_id = command.get('id')
            src = command.get('src')
            dst = command.get('dst')
            amount = command.get('amount')

            if type(amount) is not int or amount <= 0:
                results.append({'error': 'amount'})
                continue
            if type(src) is not str or type(dst) is not str or src not in balances or dst not in balances:
                results.append({'error': 'account'})
                continue
            if type(transfer_id) is not str or not transfer_id:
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
            continue

        results.append({'error': 'op'})

    return {'results': results, 'balances': balances}
