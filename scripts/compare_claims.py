"""Check research correspondence by source. A match is a reviewer-entered hypothesis."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from research_io import record,collection,checked,key_ok,require,useful,run_cli

RELATIONS={'same','broader','narrower','different','unknown'}


def compare(spec,root):
    record(spec,('version','ledger','questions'))
    require(type(spec['version']) is int and spec['version']==1,'unsupported format')
    ledger,status=checked(root,spec['ledger'])
    sources={x['id']:x for x in ledger.get('sources',[])}
    seen=set()
    answer={}
    for q in collection(spec['questions'],'questions'):
        record(q,('id','claim','axes','test','comparisons'))
        key=q['id']
        require(key_ok(key) and key not in seen,'duplicate or invalid question id')
        seen.add(key)
        useful(q['claim'],key+' claim')
        useful(q['test'],key+' counterexample')
        axes=q['axes']
        require(isinstance(axes,dict) and len(axes)>=2,key+': need at least two distinct dimensions')
        for axis,condition in axes.items():
            require(key_ok(axis),key+': bad axis')
            useful(condition,key+'.'+axis)
        results={}
        for item in collection(q['comparisons'],'comparisons'):
            record(item,('source','locator','cells','check'))
            s=item['source']
            require(key_ok(s) and s in sources and s not in results,key+': duplicate or unresolved source '+str(s))
            loc=useful(item['locator'],s+' location')
            useful(item['check'],s+' separating check')
            cells=item['cells']
            require(isinstance(cells,dict) and set(cells)==set(axes),key+'/'+s+': dimension mismatch')
            weak=sources[s]['level'] in ('abstract','metadata')
            unknown=[]
            different=[]
            comparable=[]
            for axis,cell in cells.items():
                label=key+'/'+s+'/'+axis
                record(cell,('relation','basis'),('locator',))
                rel=cell['relation']
                require(rel in RELATIONS,label+': invalid relation')
                useful(cell['basis'],label+' evidence')
                if 'locator' in cell:
                    useful(cell['locator'],label+' locator')
                require(not weak or rel=='unknown',label+': abstract or metadata requires unknown')
                if rel=='unknown':
                    unknown.append(axis)
                elif rel in ('narrower','different'):
                    different.append(axis)
                elif rel=='broader':
                    comparable.append(axis)
            verdict=('unresolved' if unknown else 'distinction_recorded' if different else
                     'test_reduction' if comparable else 'check_equivalence')
            results[s]=dict(status=verdict,unknown=unknown,differences=different,
                             broader=comparable,locator=loc)
        answer[key]=dict(by_source=results,
            same_source_review=[s for s,r in results.items() if r['status'] in ('test_reduction','check_equivalence')],
            pending_sources=[s for s,r in results.items() if r['unknown']])
    return {'status':'PASS','stage':ledger['stage'],'questions':answer,'warnings':status['warnings'],
            'scope':'Record checks only. No automated determination of equivalence, proof or novelty.'}


if __name__=='__main__':
    raise SystemExit(run_cli(__doc__,compare))
