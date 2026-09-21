def run(initial, commands):
    balances = dict(initial)
    successful = {}
    results = []

    def account_exists(value):
        if not isinstance(value, str):
            return False
        try:
            return value in balances
        except (TypeError, ValueError):
            return False

    for command in commands:
        if not isinstance(command, dict):
            results.append({'error': 'command'})
            continue

        op = command.get('op')

        if op == 'balance':
            account = command.get('account')
            if account_exists(account):
                results.append(balances[account])
            else:
                results.append({'error': 'account'})
            continue

        if op == 'transfer':
            amount = command.get('amount')
            if type(amount) is not int or amount <= 0:
                results.append({'error': 'amount'})
                continue

            src = command.get('src')
            dst = command.get('dst')
            if not account_exists(src) or not account_exists(dst):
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
            continue

        results.append({'error': 'command'})

    return {'results': results, 'balances': balances}
