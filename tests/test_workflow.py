"""Behavioral tests, Python 3.10+, standard library only. No web or research files."""
import copy
import hashlib
import itertools
import json
from fractions import Fraction as F
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT/'examples'
sys.path.insert(0, str(ROOT/'scripts'))
import boundary_audit as ba
import evidence as ev
import split_guard as sg


def run(name, *args, code=0):
    p = subprocess.run([sys.executable,'-I','-B','-X','utf8',
                        str(ROOT/'scripts'/name),*map(str,args)],
                       cwd=ROOT, capture_output=True,encoding='utf8')
    if p.returncode!=code:
        raise AssertionError((p.returncode,code,p.stderr,p.stdout[:500]))
    return json.loads(p.stdout)


def jsonfile(name):
    return json.loads((DEMO/name).read_text('utf8'))


class ScoreTests(unittest.TestCase):
    def test_legacy_probe(self):
        args = 'boundary_probe.py','examples/series.csv','--warmup','48'
        a = run(*args)
        self.assertEqual(a,run(*args))
        self.assertEqual((a['pairs'],a['positive'],a['variants']),(15,12,24))
        self.assertEqual([len(a['witnesses'][m]['reversal']) for m in ('AUROC','AP')],[14,13])

    def test_recovery_on_same_ray(self):
        out = run('boundary_audit.py','examples/five.csv','--trace','--radius',2)
        self.assertEqual(out['moves'],6)
        for metric,want in [('AUROC',['5/6','1/2','3/4']),('AP',['11/12','1/2','1/2'])]:
            row=out['metrics'][metric]
            path=[row['baseline'],*row['recovery']]
            self.assertEqual([r['a'] for r in path],want)
            self.assertEqual([r['winner'] for r in path],list('ABA'))
            self.assertEqual([(r['side'],r['delta']) for r in row['recovery']],[('end',-1),('end',-2)])
            self.assertEqual(row['minimum']['distance'],1)

    def test_status_and_margin(self):
        x=[1,4,2,5,3]
        y=[0,1,1,1,0]
        z=ba.simulate(y,x,x)
        self.assertEqual(z['metrics']['AP']['status'],'original_tie')
        z=ba.simulate(y,x,[0]*5,radius=1,margin=1)
        self.assertLessEqual(z['metrics']['AP']['both_margin'],z['metrics']['AP']['reversals'])
        z=ba.simulate(y,x,[3,2,5,1,4],radius=2,margin=1)
        self.assertTrue(z['metrics']['AP']['reversals'])
        self.assertIsNone(z['metrics']['AP']['first_margin'])
        z=ba.simulate(y,x,x,relative='0.10')
        self.assertEqual(z['moves'],0)
        self.assertEqual(z['metrics']['AUROC']['status'],'no_legal_move')
        self.assertIsNone(z['metrics']['AP']['uniform_fraction'])
        z=ba.simulate([0,1,1,0],[0,3,4,1],[3,0,1,4],radius=1)
        self.assertEqual(z['metrics']['AUROC']['status'],'none_within_budget')

    def test_ties_are_separate(self):
        # A rank reversal requires two strict signs. A new tie and departure from a tie differ.
        y=[0,1,1,0]
        scores=list(itertools.product(range(2),repeat=4))
        kinds=set()
        for a,b in itertools.combinations(scores,2):
            r=ba.simulate(y,a,b,radius=1)
            for m,row in r['metrics'].items():
                if row['new_ties']:
                    self.assertEqual(row['first_tie']['winner'],'tie')
                    self.assertNotEqual(row['baseline']['winner'],'tie')
                    kinds.add(m+' tie')
                if row['unties']:
                    self.assertEqual(row['reversals'],0)
                    self.assertEqual(row['baseline']['winner'],'tie')
                    self.assertNotEqual(row['first_untie']['winner'],'tie')
                    kinds.add(m+' untie')
        self.assertEqual(len(kinds),4)

    def test_tie_metrics_exhaustive(self):
        # Independent definition via cross-class pairs and precision per positive.
        cases = 0
        for n in range(2,6):
            for s in itertools.product(range(3),repeat=n):
                groups = ba.grouping(s)
                for y in itertools.product((0,1),repeat=n):
                    if len(set(y))<2:
                        continue
                    p = [i for i in range(n) if y[i]]
                    q = [i for i in range(n) if not y[i]]
                    twice=sum((s[i]>s[j])*2+(s[i]==s[j]) for i in p for j in q)
                    ap = sum(F(sum(s[j]>=s[i] for j in p),sum(v>=s[i] for v in s)) for i in p)/len(p)
                    self.assertEqual(ba.metrics(groups,y),{'AUROC':F(twice,2*len(p)*len(q)),'AP':ap})
                    cases += 1
        self.assertEqual(cases,8604)

    def test_all_moves_against_relabeling(self):
        # Construct new *labels* first. Compare their ordered transition lists.
        def edges(y):
            padded = (0,)+y+(0,)
            return [i for i in range(len(y)+1) if padded[i]!=padded[i+1]]
        cases=0
        for n in range(2,9):
            universe = {y:edges(y) for y in itertools.product((0,1),repeat=n) if 0<sum(y)<n}
            for y,old in universe.items():
                candidates = []
                for z,new in universe.items():
                    if len(new)!=len(old):
                        continue
                    changed = [k for k,(a,b) in enumerate(zip(old,new)) if a!=b]
                    if len(changed)!=1:
                        continue
                    k=changed[0]
                    lo,hi=old[(k//2)*2:(k//2)*2+2]
                    d=new[k]-old[k]
                    candidates.append((z,(k//2+1,'end' if k%2 else 'start',old[k],d),lo,hi))
                for radius,rel,edge,minimum in [(8,None,False,2),(3,F(1,2),False,2),(2,None,True,1)]:
                    want={(key,z) for z,key,a,b in candidates if abs(key[3])<=radius
                          and b-a>=minimum and (edge or (a>0 and b<n))
                          and (rel is None or abs(key[3])<=rel*(b-a))}
                    got=[(t,tuple(z)) for t,z in ba.moves(y,radius,rel,edge,minimum)]
                    self.assertEqual(set(got),want)
                    self.assertEqual(len(got),len(set(got)))
                    self.assertLessEqual(len(got),2*n)
                cases+=1
        self.assertEqual(cases,494)

    def test_malformed_input(self):
        for y,a,b in [([0,0],[1,2],[2,1]),([1,2],[1,2],[1,2]),
                      ([0,1],[2],[3,1]),([0,1],['NaN',2],[1,0])]:
            with self.assertRaises(ValueError):
                ba.simulate(y,a,b)
        for opt in [dict(eps=-1),dict(min_length=0),dict(relative='-0.1'),dict(radius=0)]:
            with self.assertRaises(ValueError):
                ba.simulate([0,1],[1,0],[1,0],**opt)


    def test_cli_refuses_ambiguous_headers(self):
        with tempfile.TemporaryDirectory() as d:
            bad=Path(d)/'input.csv'
            for name,file,args in [('boundary_probe.py','series.csv',['--warmup','48']),
                                   ('boundary_audit.py','five.csv',[])]:
                lines=(DEMO/file).read_text('utf8').splitlines()
                extra=[lines[0]+',Label']+[s+',1' for s in lines[1:]]
                for malformed in [extra,lines+['0,1,1,0,0']]:
                    bad.write_text('\n'.join(malformed)+'\n',encoding='utf8')
                    cp=subprocess.run([sys.executable,'-I','-B',str(ROOT/'scripts'/name),str(bad),*args],
                                      capture_output=True,encoding='utf8')
                    self.assertNotEqual(cp.returncode,0)
                    self.assertEqual(cp.stdout,'')

    def test_variable_denominator_counterexample(self):
        # A ranks objects 1,2,3,4. B ranks them 4,2,3,1. Object 4 is always positive.
        g=[ba.grouping(s) for s in ([4,3,2,1],[1,3,2,4])]
        diff = [F(0),F(0)]
        for x in itertools.product((0,1),repeat=3):
            y=(*x,1)
            # AP=1 on an all-positive list. AUROC is not evaluated in this example.
            a,b=[ba.metrics(order,y)['AP'] if sum(y)<4 else F(1) for order in g]
            term=(-1)**(3-sum(x))*(a-b)
            diff[0]+=term
            diff[1]+=sum(y)*term
        self.assertEqual(diff,[F(7,36),F(0)])

class SplitTests(unittest.TestCase):
    def setUp(self):
        self.rows=sg.read_table((DEMO/'split.csv').read_bytes())
        self.seen=sg.read_table((DEMO/'seen.csv').read_bytes())
        self.plan=jsonfile('plan.json')

    def audit(self):
        return sg.review(self.rows,self.seen,self.plan)

    def test_clean(self):
        r=run('split_guard.py','examples/split.csv','--history','examples/seen.csv','--plan','examples/plan.json')
        self.assertEqual((r['status'],r['evaluation_rows'],r['excluded']),('PASS',1,1))

    def test_conflicts(self):
        for key,value,what in [('entity','E1 ','entity_overlap'),('id','d1','duplicate_id'),
                               ('sha256','c'*64,'content_overlap'),('id','pilot','seen_id'),
                               ('sha256','x'*64,'bad_sha256')]:
            with self.subTest(what=what):
                self.setUp()
                self.rows[1][key]=value
                self.assertTrue(any(e.startswith(what+':') for e in self.audit()['errors']))
        self.setUp()
        self.rows[1]['id']='old'
        self.seen[0]['id']='old'
        self.assertIn('seen_id:old',self.audit()['errors'])

    def test_label_mask_only(self):
        self.rows[1]['labels_sha']=self.seen[0]['labels_sha']='f'*64
        self.assertEqual(self.audit()['status'],'PASS')
        self.assertTrue(self.audit()['warnings'])

    def test_unknowns(self):
        self.rows[1]['entity']='未知'
        self.assertEqual(self.audit()['status'],'INCOMPLETE')
        self.rows[1]['role']='exclude'
        self.assertIn('no_evaluation_objects',self.audit()['pending'])
        self.seen=None
        self.assertIn('history_missing',self.audit()['pending'])

    def test_forward(self):
        self.plan.update(isolation='forward',embargo=0)
        self.rows[0].update(entity='E',start='10',stop='20')
        self.seen[0].update(start='0',stop='7')
        for left,gap,status in [(20,0,'PASS'),(20,1,'FAIL'),(21,1,'PASS'),(19,0,'FAIL'),(1,0,'FAIL')]:
            self.rows[1].update(entity='E',start=str(left),stop=str(left+2))
            self.plan['embargo']=gap
            self.assertEqual(self.audit()['status'],status)

    def test_lock(self):
        with tempfile.TemporaryDirectory() as d:
            loc=Path(d)
            paths={'manifest':DEMO/'split.csv','history':DEMO/'seen.csv','plan':loc/'plan.json'}
            paths['plan'].write_bytes((DEMO/'plan.json').read_bytes())
            lock=loc/'demo.lock'
            self.assertTrue(sg.lock_action(paths,create=lock)['lock_created'])
            self.assertTrue(sg.lock_action(paths,verify=lock)['lock_matches'])
            with self.assertRaises(FileExistsError):
                sg.lock_action(paths,create=lock)
            paths['plan'].write_bytes(paths['plan'].read_bytes()+b' ')
            self.assertIn('fingerprint_changed',sg.lock_action(paths,verify=lock)['errors'])
            paths.pop('history')
            new=loc/'absent.lock'
            self.assertFalse(sg.lock_action(paths,create=new)['lock_created'])
            self.assertFalse(new.exists())

    def test_missing_metadata_and_history(self):
        for marker in ['NaN','<NA>','NaT','null','unknown']:
            for field in ['entity','source','id']:
                self.setUp()
                self.rows[1][field]=marker
                self.assertNotEqual(self.audit()['status'],'PASS')
        self.setUp()
        self.seen[0].update(id='d1')
        self.assertIn('history_conflict:d1',self.audit()['errors'])
        self.setUp()
        self.plan.update(isolation='forward')
        for r in [self.rows[0],self.seen[0]]:
            r.update(start='10',stop='30')
        self.rows[1].update(start='1',stop='2')
        self.assertIn('no_past_for_entity:e1',self.audit()['pending'])
        self.rows[1].update(entity='e1',start='31',stop='40')
        self.rows.append(dict(self.rows[1],id='second',start='33',sha256='d'*64))
        self.assertIn('overlapping_eval_windows:second',self.audit()['warnings'])

class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.spec=jsonfile('evidence.json')

    def test_working(self):
        r=run('evidence.py','examples/evidence.json')
        self.assertEqual(r['status'],'PASS')
        self.assertTrue(r['manuscript_checked'])
        self.assertEqual(r['crosschecks']['N1']['fraction'],'1/3')
        self.assertEqual(r['crosschecks']['N3']['exact'],'0')
        self.assertEqual(r['crosschecks']['N2']['exact'],'1/6')

    def rejects(self,spec,reason):
        result=ev.audit(spec,DEMO)
        self.assertEqual(result['status'],'FAIL')
        self.assertIn(reason,' '.join(result['errors']))

    def test_changed_ledger(self):
        for fields,reason in [
            ({'where':{'metric':'unknown'}},'no matching row'),
            ({'where':{}},'not unique'),
            ({'fraction':'2/6'},'count mismatch'),
            ({'fraction':'1/4'},'count mismatch'),
            ({'reported':'33.34%'},'mismatch'),
            ({'reported':'0.33'},'percent units')]:
            spec=copy.deepcopy(self.spec)
            spec['checks'][0].update(fields)
            self.rejects(spec,reason)
        self.spec['files']['counts']['sha256']='0'*64
        self.rejects(self.spec,'file hash mismatch')

    def test_malformed_data_and_duplicates(self):
        d=sg.read_table((DEMO/'detail.csv').read_bytes())
        check=self.spec['checks'][1]
        with self.assertRaisesRegex(ValueError,'duplicate grouping key'):
            ev.recalc(d+[d[0]],check)
        with self.assertRaises(ValueError):
            sg.read_table(b'score,score\n0.5,1\n')
        with self.assertRaisesRegex(ValueError,'duplicate key'):
            sg.read_json(b'{"stage":"a","stage":"b"}')
        for v in ['NaN','Infinity','-Inf','none','']:
            d[0]['conditional']=v
            with self.assertRaises(ValueError):
                ev.recalc(d,check)
        with self.assertRaises(ValueError):
            ev.recalc([dict(a='0',b='0')],dict(op='ratio',where={},numerator='a',denominator='b'))

    def test_recompute_and_round(self):
        d=[dict(k='1',a='0.125'),dict(k='2',a='-0.05')]
        for op,v in [('sum','0.08'),('count','2'),('mean','3.75%')]:
            self.assertEqual(ev.recalc(d,dict(op=op,field='a',where={},keys=['k'],reported=v))['reported'],v)
        r=ev.recalc(d,dict(op='cell',where={'k':'1'},field='a',reported='0.13'))
        self.assertEqual(r['exact'],'1/8')

    def test_literature_integrity(self):
        item=dict(self.spec['sources'][0],id='R2',doi='https://doi.org/10.1145/1148170.1148219')
        self.spec['sources'].append(item)
        self.rejects(self.spec,'duplicate DOI')
        self.spec['sources'].pop()
        for key,value,reason in [('id','R1','duplicate or invalid ID'),('class','first','classification'),
                                 ('sources',['R2'],'unresolved reference'),('falsifier','','missing falsifier'),
                                 ('statement','首次提出方法','priority assertion')]:
            spec=copy.deepcopy(self.spec)
            spec['claims'][0][key]=value
            self.rejects(spec,reason)
        self.spec['sources'][0]['level']='abstract'
        self.rejects(self.spec,'must remain open')
        self.spec['claims'][0]['class']='open'
        r=ev.audit(self.spec,DEMO)
        self.assertEqual(r['status'],'PASS')
        self.assertTrue(r['warnings'])
        self.spec['sources'][0]['locator']=''
        self.rejects(self.spec,'missing locator')

    def test_manuscript_location(self):
        doc=(DEMO/'excerpt.md').read_text('utf8')
        item=self.spec['checks'][0]
        for a,b in [('33.33%','33.34%'),('33.33%','133.33%'),('33.33%','−33.33%'),
                    ('33.33%','33.33'),('1/3','1/30'),('AP','AUROC'),('[N1]','[N1] [N1]')]:
            with self.subTest(change=b), self.assertRaises(ValueError):
                ev.verify_text(doc.replace(a,b),'N1',item,True)
        with self.assertRaisesRegex(ValueError,'citation mismatch'):
            ev.verify_text(doc.replace('[R1]','[R2]'),'Q1',self.spec['claims'][0],False)

    def test_no_external_paths(self):
        self.spec['files']['counts']['path']='../secret.csv'
        with self.assertRaisesRegex(ValueError,'relative'):
            ev.audit(self.spec,DEMO)


    def test_nonlocal_binding_and_doi(self):
        doc=(DEMO/'excerpt.md').read_text('utf8')
        for line in ['[N1] AP 0/3 (0.00%) [N3] AUROC 1/3 (33.33%)',
                     '[N1] AP 0/3 (0.00%), AUROC 1/3 (33.33%)',
                     '[N1] AP 1/3 (- 33.33%)','[N1] AP 1/3 (− 33.33%)',
                     '[N1] AP 比较 AUROC 1/3（33.33%）']:
            with self.subTest(line=line), self.assertRaises(ValueError):
                ev.verify_text(line,'N1',self.spec['checks'][0],True)
        with self.assertRaises(ValueError):
            ev.verify_text(doc.replace('[R1]','[R1] [R2, R3]'),'Q1',self.spec['claims'][0],False)
        self.spec['sources'].append(dict(self.spec['sources'][0],id='R2',title='Other',
            doi='',url='https://doi.org/10.1145%2F1148170.1148219?src=landing#citation'))
        self.rejects(self.spec,'duplicate DOI')

    def test_no_confirmatory_promotion(self):
        s=copy.deepcopy(self.spec)
        s['stage']='confirmatory'
        with self.assertRaisesRegex(ValueError,'locked split'):
            ev.audit(s,DEMO)
        with tempfile.TemporaryDirectory() as d:
            home=Path(d)
            paths={}
            for k,f in [('manifest','split.csv'),('history','seen.csv'),('plan','plan.json')]:
                paths[k]=home/f
                paths[k].write_bytes((DEMO/f).read_bytes())
            sg.lock_action(paths,create=home/'protocol.lock')
            paths['lock']=home/'protocol.lock'
            paths['rows']=home/'rows.csv'
            paths['rows'].write_bytes(b'id,score\ne1,0.5\n')
            def files():
                return {k:{'path':v.name,'sha256':sg.digest(v.read_bytes())} for k,v in paths.items()}
            config={k:k for k in ('manifest','history','plan','lock')}
            config['units']={'rows':'id'}
            s={'version':1,'stage':'confirmatory','confirmation':config,'files':files(),
               'checks':[dict(id='T1',file='rows',where={},op='mean',keys=['id'],field='score',reported='0.5')]}
            self.assertEqual(ev.audit(s,home)['status'],'PASS')
            paths['rows'].write_bytes(b'id,score\nd1,0.5\n')
            s['files']=files()
            with self.assertRaisesRegex(ValueError,'population'):
                ev.audit(s,home)
            paths['plan'].write_bytes(paths['plan'].read_bytes()+b' ')
            s['files']=files()
            with self.assertRaisesRegex(ValueError,'fingerprint'):
                ev.audit(s,home)

class PackageTests(unittest.TestCase):
    def test_upstream_hashes(self):
        packages=jsonfile_manifest()
        self.assertEqual(len(packages),7)
        self.assertEqual(sum(len(s['files']) for s in packages.values()),127)
        for r in packages.values():
            for name,item in r['files'].items():
                self.assertEqual(hashlib.sha256((ROOT/name).read_bytes()).hexdigest(),item['sha256'],name)

    def test_document_targets(self):
        import re
        for f in ROOT.rglob('*.md'):
            for dst in re.findall(r'\]\(([^)\n]+)\)',f.read_text('utf-8')):
                local=dst.split('#')[0]
                if not local or local.startswith(('https://','http://')):
                    continue
                target=(f.parent/local).resolve()
                self.assertTrue(target.is_relative_to(ROOT) and target.exists(),(f.name,local))


def jsonfile_manifest():
    return json.loads((ROOT/'references/sources.json').read_text('utf8'))


if __name__=='__main__':
    unittest.main()
