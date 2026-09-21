import importlib.util
from pathlib import Path
import unittest

spec=importlib.util.spec_from_file_location('cases',Path(__file__).resolve().parents[1]/'benchmarks/context_v0/cases.py')
cases=importlib.util.module_from_spec(spec);spec.loader.exec_module(cases)


class BenchmarkOracles(unittest.TestCase):
    def test_retry_after_insufficient_funds_and_successful_duplicate(self):
        transfer=lambda i,a,b,n:dict(op='transfer',id=i,src=a,dst=b,amount=n)
        result=cases.ledger({'a':0,'b':9},[transfer('x','a','b',9),transfer('y','b','a',9),transfer('x','a','b',9),transfer('x','a','b',9)])
        self.assertEqual(result,{'results':[{'error':'funds'},{'ok':True},{'ok':True},{'ok':True}],'balances':{'a':0,'b':9}})

    def test_mvcc_phantom_aba_and_closed_transaction(self):
        args=next(cases.samples('mvcc'))
        args[1].append({'op':'get','id':'a','key':'x1'})
        result=cases.mvcc(*args)
        self.assertEqual(result['results'][-2:],[{'error':'conflict'},{'error':'missing'}])
        self.assertEqual(result['values'],{})

    def test_mvcc_same_value_write_invalidates_reader(self):
        result=cases.mvcc({'x':0},[dict(op='begin',id='a'),dict(op='get',id='a',key='x'),dict(op='begin',id='b'),dict(op='put',id='b',key='x',value=0),dict(op='commit',id='b'),dict(op='commit',id='a')])
        self.assertEqual(result['results'][-1],{'error':'conflict'})

    def test_temporal_windows_cannot_be_merged(self):
        self.assertIsNone(cases.temporal(*next(cases.samples('temporal'))))
        self.assertEqual(cases.temporal(2,[{'u':0,'v':1,'duration':3,'windows':[[5,8]]}],0,1,0),8)

    def test_scheduler_cycles_empty_intervals_and_ties(self):
        stream=cases.samples('scheduler')
        self.assertEqual(cases.scheduler(*next(stream)),['a','b'])
        self.assertEqual(cases.scheduler(*next(stream)),['b','c'])
        jobs=[dict(id='a',start=0,end=0,demand=1,profit=0,requires=[]),dict(id='b',start=0,end=0,demand=1,profit=1,requires=[])]
        self.assertEqual(cases.scheduler(jobs,0),['a','b'])

    def test_frozen_sample_counts(self):
        self.assertEqual({n:sum(1 for _ in cases.samples(n)) for n in cases.CASES}, {'ledger':161,'mvcc':181,'temporal':322,'scheduler':162})


if __name__=='__main__':unittest.main()
