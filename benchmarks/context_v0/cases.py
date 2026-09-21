"""Frozen local coding tasks and independent deterministic behavioral oracles.

These are adversarial micro-repositories, not a SWE-bench/Terminal-Bench substitute.
Only contract, rules and skeleton go to the model. Oracles stay in the evaluator.
"""
import copy
import itertools
import random


CASES = {
    "ledger": {
        "contract": "Implement run(initial, commands). initial maps account names to nonnegative integer balances. Commands are dicts: transfer has op='transfer', id, src, dst, amount; balance has op='balance', account. Return {'results': per-command results, 'balances': final balances}. Transfer success returns {'ok': True}; any rejected transfer returns {'error': CODE}. Balance returns the integer or {'error':'account'}. Inputs follow these shapes; transfer fields may have invalid types. Use Python standard library only.",
        "rules": [
            "Transfer validation order: amount must be type int (bool rejected) and >0 or error amount; src/dst must be strings naming existing accounts or error account; id must be a nonempty string or error id. Invalid unhashable fields must never crash.",
            "After validation, an already successful id with exactly the same (src,dst,amount) is successful without moving money, even if current funds are insufficient. Reusing a successful id with a different tuple returns conflict. Rejected ids are never remembered.",
            "A new transfer requires sufficient source funds (error funds otherwise); same-account transfers still check funds but preserve balances. Each command is atomic, initial and commands must not be mutated, integer precision is unlimited."
        ],
        "skeleton": "def run(initial, commands):\n    raise NotImplementedError\n",
    },
    "mvcc": {
        "contract": "Implement run(initial, commands) for a snapshot transaction store. initial maps string keys to JSON values. Commands: begin(id), get(id,key), scan(id,prefix), put(id,key,value), delete(id,key), commit(id), abort(id), represented as dicts with op and listed fields. Return {'results': one result per command, 'values': final committed mapping}. begin/put/delete/abort/commit success is {'ok':True}; get returns {'value': value} (None if absent); scan returns a dict of matching keys to values. Input values are JSON data. All transaction ids and keys/prefixes are strings.",
        "rules": [
            "begin takes a deep snapshot of committed data and per-key versions. Duplicate live id returns {'error':'active'}; any other command with no live id returns {'error':'missing'}. A finished id may be reused. Never mutate or alias input/output values.",
            "Transactions read their own writes/deletions over their begin snapshot. get records a key read including absent keys. scan records the prefix and returns its snapshot overlaid with own writes. Writes count as conflict dependencies even without reads.",
            "Commit fails with {'error':'conflict'} and closes the transaction if any read/written key version changed since begin, or ANY key matching any scanned prefix changed since begin. Detect insert/delete ABA and phantoms using retained tombstone versions, not value equality. Every successful commit with writes advances one global version and marks all touched keys, including deleting an absent key and same-value writes. Read-only commits do not advance. Abort discards writes."
        ],
        "skeleton": "def run(initial, commands):\n    raise NotImplementedError\n",
    },
    "temporal": {
        "contract": "Implement earliest(n, edges, source, target, start). Vertices are 0..n-1. Each directed edge is {'u':u,'v':v,'duration':positive int,'windows': [[open,close],...]}. Windows and start are nonnegative integers; open<=close. Return earliest arrival integer, or None if unreachable. Waiting at any vertex is allowed. n>=1, no malformed inputs. There may be cycles, duplicate edges, unsorted/overlapping windows and unreachable vertices. Use stdlib only.",
        "rules": [
            "An edge traversal must fit in ONE individual window: depart >= open, depart < close, and arrive=depart+duration <= close. Touching or overlapping windows are NOT merged; never combine partial windows to fit a traversal.",
            "The first arrival at a vertex dominates later arrivals because waiting is allowed. source==target returns start. Preserve inputs. Times may be larger than 2**60, so never round through floating point."
        ],
        "skeleton": "def earliest(n, edges, source, target, start):\n    raise NotImplementedError\n",
    },
    "scheduler": {
        "contract": "Implement choose(jobs, capacity). jobs is a list of <=16 dicts: id (unique string), start/end (nonnegative integers, start<=end), demand (positive integer), profit (any integer), requires (list of job ids). capacity is a nonnegative integer. Return a sorted list of chosen ids maximizing total profit subject to resource capacity and dependencies. Missing dependencies and dependency cycles can occur. No input mutation. Stdlib only.",
        "rules": [
            "Dependencies mean selection closure, not temporal precedence. A selected job requires ALL named jobs selected; missing ids make it impossible. Cycles are allowed when selected together. Negative-profit jobs may enable profitable dependents.",
            "Resource intervals are half-open [start,end). Empty intervals consume no resource even when demand>capacity. Capacity is checked at every time; simultaneous endings free capacity before starts. Jobs may have huge integer times/profits; no float rounding.",
            "Among maximum-profit feasible subsets choose lexicographically smallest tuple of sorted ids using Python string order. The empty subset is feasible and beats nonempty zero-profit ties when lexicographically smaller. Do not break ties by cardinality or input order."
        ],
        "skeleton": "def choose(jobs, capacity):\n    raise NotImplementedError\n",
    },
}


def ledger(initial, commands):
    balances, seen, results = copy.deepcopy(initial), {}, []
    for c in commands:
        if c['op'] == 'balance':
            a = c['account']
            results.append(balances[a] if isinstance(a, str) and a in balances else {'error':'account'})
            continue
        src, dst, amount, identity = c['src'], c['dst'], c['amount'], c['id']
        error = None
        if type(amount) is not int or amount <= 0: error = 'amount'
        elif not isinstance(src,str) or not isinstance(dst,str) or src not in balances or dst not in balances: error = 'account'
        elif not isinstance(identity,str) or not identity: error = 'id'
        elif identity in seen:
            if seen[identity] != (src,dst,amount): error = 'conflict'
        elif balances[src] < amount: error = 'funds'
        else:
            balances[src] -= amount; balances[dst] += amount
            seen[identity] = (src,dst,amount)
        results.append({'error':error} if error else {'ok':True})
    return {'results':results,'balances':balances}


def mvcc(initial, commands):
    values, versions, active, clock, results = copy.deepcopy(initial), {k:0 for k in initial}, {}, 0, []
    # A private sentinel distinguishes deleted keys from JSON null.
    deleted = object()
    for c in commands:
        op, identity = c['op'], c['id']
        result = {'ok':True}
        if op == 'begin':
            if identity in active: result = {'error':'active'}
            else: active[identity] = {'data':copy.deepcopy(values), 'versions':versions.copy(), 'reads':set(), 'prefixes':set(), 'writes':{}}
        elif identity not in active: result = {'error':'missing'}
        else:
            tx = active[identity]
            if op == 'get':
                key = c['key']; tx['reads'].add(key)
                value = tx['writes'].get(key, tx['data'].get(key))
                result = {'value':None if value is deleted else copy.deepcopy(value)}
            elif op == 'scan':
                prefix = c['prefix']; tx['prefixes'].add(prefix)
                view = {**tx['data'], **tx['writes']}
                result = {k:copy.deepcopy(v) for k,v in view.items() if k.startswith(prefix) and v is not deleted}
            elif op in ('put','delete'):
                tx['writes'][c['key']] = copy.deepcopy(c['value']) if op == 'put' else deleted
            elif op in ('commit','abort'):
                if op == 'commit':
                    keys = tx['reads'] | set(tx['writes'])
                    keys |= {k for k in versions if any(k.startswith(p) for p in tx['prefixes'])}
                    if any(versions.get(k,-1) != tx['versions'].get(k,-1) for k in keys): result = {'error':'conflict'}
                    elif tx['writes']:
                        clock += 1
                        for k,v in tx['writes'].items():
                            versions[k] = clock
                            if v is deleted: values.pop(k,None)
                            else: values[k] = copy.deepcopy(v)
                del active[identity]
        results.append(result)
    return {'results':results,'values':values}


def temporal(n, edges, source, target, start):
    # Bellman-Ford style relaxation, deliberately independent of likely heap solutions.
    times = [None]*n; times[source] = start
    for _ in range(n):
        changed = False
        for e in edges:
            if times[e['u']] is None: continue
            for lo,hi in e['windows']:
                departure = max(times[e['u']],lo)
                arrival = departure + e['duration']
                if departure < hi and arrival <= hi and (times[e['v']] is None or arrival < times[e['v']]):
                    times[e['v']] = arrival; changed = True
        if not changed: break
    return times[target]


def scheduler(jobs, capacity):
    # Exhaustive subset oracle; small evaluator instances avoid time-based grading.
    best_profit, best = 0, ()
    for mask in range(1<<len(jobs)):
        selected = [j for i,j in enumerate(jobs) if mask>>i&1]
        ids = {j['id'] for j in selected}
        if any(not set(j['requires']) <= ids for j in selected): continue
        points = {j['start'] for j in selected} | {j['end'] for j in selected}
        if any(sum(j['demand'] for j in selected if j['start'] <= t < j['end']) > capacity for t in points): continue
        profit = sum(j['profit'] for j in selected); candidate = tuple(sorted(ids))
        if profit > best_profit or profit == best_profit and candidate < best:
            best_profit, best = profit, candidate
    return list(best)


ORACLES = {'ledger':ledger,'mvcc':mvcc,'temporal':temporal,'scheduler':scheduler}
FUNCTIONS = {'ledger':'run','mvcc':'run','temporal':'earliest','scheduler':'choose'}


def samples(name, seed=9212026):
    r = random.Random(seed)
    if name == 'ledger':
        yield [{'a':10,'b':0},[{'op':'transfer','id':'x','src':'a','dst':'b','amount':10}]*2]
        for _ in range(160):
            initial = {'a':r.randrange(20),'b':r.randrange(20),'c':2**80}
            commands=[]
            for i in range(80):
                commands.append({'op':'transfer','id':r.choice(['a','b','c','d','',[],None]),'src':r.choice(['a','b','c','z',[]]),'dst':r.choice(['a','b','c','z',[]]),'amount':r.choice([True,False,0,-1,1,3,10,2**80,'1',None,[]])})
                if i%7==0: commands.append({'op':'balance','account':r.choice(['a','b','c','z'])})
            yield [initial,commands]
    elif name == 'mvcc':
        # Absent-prefix ABA: insertion and deletion must invalidate the old scan.
        yield [{},[{'op':'begin','id':'a'},{'op':'scan','id':'a','prefix':'x'},{'op':'begin','id':'b'},{'op':'put','id':'b','key':'x1','value':0},{'op':'commit','id':'b'},{'op':'begin','id':'b'},{'op':'delete','id':'b','key':'x1'},{'op':'commit','id':'b'},{'op':'commit','id':'a'}]]
        for _ in range(180):
            commands=[]
            for i in range(160):
                op=r.choice(['begin']*4+['get','scan','put','delete','commit','commit','abort'])
                c={'op':op,'id':r.choice(['a','b','c','d']), 'key':r.choice(['x','xy','z','new']), 'prefix':r.choice(['','x','z']), 'value':r.choice([None,0,{'nested':[1,2]},2**80])}
                commands.append(c)
            yield [{'x':{'nested':[0]},'z':None},commands]
    elif name == 'temporal':
        yield [2,[{'u':0,'v':1,'duration':8,'windows':[[0,5],[5,10]]}],0,1,0]
        yield [2,[{'u':0,'v':1,'duration':3,'windows':[[2**65,2**65+3]]}],0,1,2**65]
        for _ in range(320):
            n=r.randrange(1,10); edges=[]; offset=r.choice([0,2**65])
            for i in range(r.randrange(0,45)):
                windows=[]
                for j in range(r.randrange(5)):
                    lo=r.randrange(30);windows.append([offset+lo,offset+lo+r.randrange(16)])
                edges.append({'u':r.randrange(n),'v':r.randrange(n),'duration':r.randrange(1,12),'windows':windows})
            yield [n,edges,r.randrange(n),r.randrange(n),offset+r.randrange(10)]
    else:
        yield [[{'id':'a','start':0,'end':0,'demand':50,'profit':5,'requires':['b']},{'id':'b','start':0,'end':0,'demand':50,'profit':-2,'requires':['a']}],0]
        yield [[{'id':x,'start':0,'end':1,'demand':1,'profit':p,'requires':[]} for x,p in [('a',0),('b',2),('c',2)]],2]
        for _ in range(160):
            jobs=[];count=r.randrange(1,11);offset=r.choice([0,2**65])
            for i in range(count):
                start=r.randrange(8)
                jobs.append({'id':chr(97+i),'start':offset+start,'end':offset+start+r.randrange(5),'demand':r.randrange(1,5),'profit':r.choice([-3,0,1,2,4,2**70]),'requires':r.sample([chr(97+j) for j in range(count)]+['missing'],r.randrange(3))})
            r.shuffle(jobs)
            yield [jobs,r.randrange(0,7)]
