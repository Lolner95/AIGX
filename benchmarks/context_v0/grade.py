"""Separate subprocess grader. Evaluator must run only disposable model outputs."""
import copy
import importlib.util
import json
import sys
from cases import FUNCTIONS, ORACLES, samples


def grade(name, module_path):
    spec = importlib.util.spec_from_file_location('candidate',module_path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    fn = getattr(module,FUNCTIONS[name])
    total=passed=0;failures=[]
    for index,args in enumerate(samples(name)):
        total+=1
        original=copy.deepcopy(args)
        expected=ORACLES[name](*copy.deepcopy(args))
        try:
            actual=fn(*args)
            equal=actual==expected and args==original
            # A subsequent call must not mutate an earlier returned result.
            snapshot=copy.deepcopy(actual);fn(*copy.deepcopy(original))
            equal=equal and snapshot==actual
            if equal: passed+=1
            elif len(failures)<8: failures.append({'case':index,'kind':'wrong_result_or_mutation'})
        except Exception as error:
            if len(failures)<8:failures.append({'case':index,'kind':type(error).__name__,'message':str(error)[:240]})
    return {'passed':passed,'total':total,'all_passed':passed==total,'failures':failures}


if __name__=='__main__':
    try:print(json.dumps(grade(sys.argv[1],sys.argv[2])))
    except Exception as error:print(json.dumps({'all_passed':False,'error':type(error).__name__+': '+str(error)}))
