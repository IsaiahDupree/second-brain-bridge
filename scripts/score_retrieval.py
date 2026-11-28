#!/usr/bin/env python3
"""Score bounded retrieval results using the vendored claude-obsidian metric."""
import importlib.util
import json
from pathlib import Path
import sys


def main():
    raw=sys.stdin.buffer.read(65537)
    if len(raw)>65536:raise ValueError('input too large')
    cases=json.loads(raw)
    if not isinstance(cases,list) or len(cases)>20:raise ValueError('invalid cases')
    p=Path(__file__).resolve().parent.parent/'third_party/claude-obsidian/retrieval_metrics.py'
    spec=importlib.util.spec_from_file_location('retrieval_metrics',p);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    rows=[]
    for case in cases:
        if not isinstance(case,dict) or set(case)!={'id','ranked','expected'} or not isinstance(case['id'],str) or not case['id'] or len(case['id'])>100:raise ValueError('invalid case')
        for field in ('ranked','expected'):
            if not isinstance(case[field],list) or len(case[field])>20 or any(not isinstance(x,str) or not x or len(x)>4096 for x in case[field]):raise ValueError('invalid page reference')
        rows.append({'id':case['id'],'metrics':module.score_ranked_pages(case['ranked'],case['expected'])})
    def mean(field):
        values=[r['metrics'][field] for r in rows if r['metrics'][field] is not None]
        return {'value':sum(values)/len(values) if values else None,'n':len(values)}
    print(json.dumps({'cases':rows,'aggregate':{key:mean(key) for key in ('recall_at_1','recall_at_5','recall_at_10','reciprocal_rank','unanswerable_correct')}},separators=(',',':')))


if __name__=='__main__':main()
