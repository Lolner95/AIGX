import copy


def run(initial, commands):
    committed = copy.deepcopy(initial)
    versions = {key: 0 for key in committed}
    global_version = 0
    active = {}
    results = []
    deleted = object()

    for command in commands:
        op = command["op"]
        txn_id = command["id"]

        if op == "begin":
            if txn_id in active:
                results.append({"error": "active"})
            else:
                active[txn_id] = {
                    "snapshot": copy.deepcopy(committed),
                    "versions": dict(versions),
                    "writes": {},
                    "reads": set(),
                    "scans": set(),
                }
                results.append({"ok": True})
            continue

        txn = active.get(txn_id)
        if txn is None:
            results.append({"error": "missing"})
            continue

        if op == "get":
            key = command["key"]
            txn["reads"].add(key)
            if key in txn["writes"]:
                value = txn["writes"][key]
                results.append({"value": None if value is deleted else copy.deepcopy(value)})
            else:
                results.append({"value": copy.deepcopy(txn["snapshot"].get(key))})

        elif op == "scan":
            prefix = command["prefix"]
            txn["scans"].add(prefix)
            value = {
                key: copy.deepcopy(item)
                for key, item in txn["snapshot"].items()
                if key.startswith(prefix)
            }
            for key, item in txn["writes"].items():
                if key.startswith(prefix):
                    if item is deleted:
                        value.pop(key, None)
                    else:
                        value[key] = copy.deepcopy(item)
            results.append(value)

        elif op == "put":
            txn["writes"][command["key"]] = copy.deepcopy(command["value"])
            results.append({"ok": True})

        elif op == "delete":
            txn["writes"][command["key"]] = deleted
            results.append({"ok": True})

        elif op == "abort":
            del active[txn_id]
            results.append({"ok": True})

        elif op == "commit":
            conflict = False
            dependencies = txn["reads"] | set(txn["writes"])
            for key in dependencies:
                if versions.get(key, 0) != txn["versions"].get(key, 0):
                    conflict = True
                    break

            if not conflict:
                for prefix in txn["scans"]:
                    keys = set(versions) | set(txn["versions"])
                    if any(
                        key.startswith(prefix)
                        and versions.get(key, 0) != txn["versions"].get(key, 0)
                        for key in keys
                    ):
                        conflict = True
                        break

            del active[txn_id]
            if conflict:
                results.append({"error": "conflict"})
            else:
                if txn["writes"]:
                    global_version += 1
                    for key, value in txn["writes"].items():
                        if value is deleted:
                            committed.pop(key, None)
                        else:
                            committed[key] = copy.deepcopy(value)
                        versions[key] = global_version
                results.append({"ok": True})

    return {"results": results, "values": copy.deepcopy(committed)}
