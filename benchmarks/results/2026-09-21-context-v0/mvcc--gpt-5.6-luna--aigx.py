from copy import deepcopy


_DELETED = object()


def run(initial, commands):
    committed = deepcopy(initial)
    versions = {key: 0 for key in committed}
    global_version = 0
    active = {}
    results = []

    for command in commands:
        op = command["op"]
        transaction_id = command.get("id")

        if op == "begin":
            if transaction_id in active:
                results.append({"error": "active"})
                continue
            active[transaction_id] = {
                "snapshot": deepcopy(committed),
                "base_versions": dict(versions),
                "reads": set(),
                "scans": [],
                "writes": {},
            }
            results.append({"ok": True})
            continue

        transaction = active.get(transaction_id)
        if transaction is None:
            results.append({"error": "missing"})
            continue

        if op == "get":
            key = command["key"]
            transaction["reads"].add(key)
            writes = transaction["writes"]
            if key in writes:
                value = writes[key]
                results.append({"value": None if value is _DELETED else deepcopy(value)})
            else:
                results.append({"value": deepcopy(transaction["snapshot"].get(key))})

        elif op == "scan":
            prefix = command["prefix"]
            transaction["scans"].append(prefix)
            view = {
                key: deepcopy(value)
                for key, value in transaction["snapshot"].items()
                if key.startswith(prefix)
            }
            for key, value in transaction["writes"].items():
                if key.startswith(prefix):
                    if value is _DELETED:
                        view.pop(key, None)
                    else:
                        view[key] = deepcopy(value)
            results.append(view)

        elif op == "put":
            transaction["writes"][command["key"]] = deepcopy(command["value"])
            results.append({"ok": True})

        elif op == "delete":
            transaction["writes"][command["key"]] = _DELETED
            results.append({"ok": True})

        elif op == "abort":
            del active[transaction_id]
            results.append({"ok": True})

        elif op == "commit":
            base_versions = transaction["base_versions"]
            changed = False

            for key in transaction["reads"] | set(transaction["writes"]):
                if versions.get(key, 0) != base_versions.get(key, 0):
                    changed = True
                    break

            if not changed:
                for prefix in transaction["scans"]:
                    if any(
                        key.startswith(prefix)
                        and version != base_versions.get(key, 0)
                        for key, version in versions.items()
                    ):
                        changed = True
                        break

            del active[transaction_id]
            if changed:
                results.append({"error": "conflict"})
            else:
                writes = transaction["writes"]
                if writes:
                    global_version += 1
                    for key, value in writes.items():
                        if value is _DELETED:
                            committed.pop(key, None)
                        else:
                            committed[key] = deepcopy(value)
                        versions[key] = global_version
                results.append({"ok": True})

        else:
            results.append({"error": "missing"})

    return {"results": results, "values": deepcopy(committed)}