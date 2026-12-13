"""Workflow v2.1, using copies of public examples with targeted faults."""
from copy import deepcopy
import hashlib,json,sys,shutil,tempfile,unittest
from pathlib import Path
HOME=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(HOME/'scripts'))
from compare_claims import compare
from revision_check import verify

class Case(unittest.TestCase):
    def setUp(self):
        work=tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.work=Path(work.name).resolve()
        self.root=self.work/'examples'
        shutil.copytree(HOME/'examples',self.root)
        self.spec=self.read('comparison.json')
        self.rev=self.read('revision.json')
        self.q=self.spec['questions'][0]
        self.item=self.q['comparisons'][0]
        self.ledger=self.read('evidence.json')

    def read(self,name):
        return json.loads((self.root/name).read_text('utf8'))

    def update(self,spec,key,data):
        path=self.root/spec[key]['path']
        path.write_text(data,encoding='utf8',newline='\n')
        spec[key]['sha256']=hashlib.sha256(path.read_bytes()).hexdigest()

    def replace(self,k,s,t,rev=None):
        rev=rev or self.rev
        text=(self.root/rev[k]['path']).read_text('utf8')
        self.assertIn(s,text)
        self.update(rev,k,text.replace(s,t))

    def compare(self):
        return compare(self.spec,self.root)['questions']['H1']

    def rerun(self):
        return verify(self.rev,self.root)

    def test_equal_known_reference(self):
        self.assertEqual(self.compare()['same_source_review'],['R1'])
        self.assertEqual(compare(self.spec,self.root)['questions']['H2']['same_source_review'],[])

    def test_no_pooled_equivalence(self):
        ref=deepcopy(self.ledger['sources'][0])
        ref.update(id='S2',title='Synthetic counterexample',url='https://example.org/other',version='test')
        ref.pop('doi',None)
        self.ledger['sources'].append(ref)
        self.update(self.spec,'ledger',json.dumps(self.ledger))
        other=deepcopy(self.item)
        other['source']='S2'
        self.item['cells']['output']['relation']='different'
        other['cells']['input']['relation']='different'
        self.q['comparisons'].append(other)
        self.assertEqual(self.compare()['same_source_review'],[])

    def test_weak_source(self):
        self.ledger['sources'][0]['level']='abstract'
        self.ledger['claims'][0]['class']='open'
        self.update(self.spec,'ledger',json.dumps(self.ledger))
        with self.assertRaisesRegex(ValueError,'requires unknown'):self.compare()
        for q in self.spec['questions']:
            for c in q['comparisons'][0]['cells'].values():c['relation']='unknown'
        self.assertEqual(self.compare()['pending_sources'],['R1'])
        self.assertEqual(self.compare()['same_source_review'],[])

    def test_broader_is_a_reduction_question(self):
        self.item['cells']['input']['relation']='broader'
        self.assertEqual(self.compare()['by_source']['R1']['status'],'test_reduction')

    def test_duplicate_or_malformed_reference(self):
        self.q['comparisons'].append(deepcopy(self.item))
        with self.assertRaisesRegex(ValueError,'duplicate'):self.compare()
        self.q['comparisons'][1]['source']='MISSING'
        with self.assertRaisesRegex(ValueError,'unresolved'):self.compare()

    def test_location_and_coverage_required(self):
        self.item['locator']=' '
        with self.assertRaisesRegex(ValueError,'location'):self.compare()
        self.item['locator']='p. 2'
        del self.item['cells']['output']
        with self.assertRaisesRegex(ValueError,'dimension'):self.compare()

    def test_valid_replies(self):
        a=self.rerun()
        self.assertEqual(a['status'],'PASS')
        self.assertEqual(a['pending'],['C3'])
        self.assertEqual(a['items']['C2']['numeric_lines']['N1'],5)

    def test_silent_omission_and_duplicate(self):
        text=(self.root/'response.md').read_text('utf8')
        self.update(self.rev,'response',text.split('[C3]')[0])
        with self.assertRaisesRegex(ValueError,'missing'):self.rerun()
        self.update(self.rev,'response',text+'\n[C3] (open) Later.')
        with self.assertRaisesRegex(ValueError,'duplicate'):self.rerun()
        self.update(self.rev,'response',text+'\nAccidentally untagged reply.')
        with self.assertRaisesRegex(ValueError,'untagged'):self.rerun()

    def test_false_resolution(self):
        self.replace('response','(open)','(resolved)')
        with self.assertRaisesRegex(ValueError,'mismatch'):self.rerun()
        self.rev['items'][2].update(state='resolved',remaining='',evidence=['Q1'])
        with self.assertRaisesRegex(ValueError,'missing edit'):self.rerun()

    def test_old_wording_or_duplicate_anchor(self):
        old=self.rev['items'][0]['old']
        text=(self.root/'current.md').read_text('utf8')
        self.update(self.rev,'current',text+'\n'+old)
        with self.assertRaisesRegex(ValueError,'retained'):self.rerun()
        self.update(self.rev,'current',text+'\n'+self.rev['items'][0]['new'])
        with self.assertRaisesRegex(ValueError,'ambiguous'):self.rerun()

    def test_bad_percentage_even_after_rehashing(self):
        self.replace('current','33.33%','33.34%')
        c=self.rev['items'][1]
        c['new']=c['new'].replace('33.33%','33.34%')
        c['numbers']['N1']=c['new']
        with self.assertRaisesRegex(ValueError,'number or unit'):self.rerun()

    def test_missing_or_unresolved_evidence(self):
        self.rev['items'][0]['evidence']=['X1']
        with self.assertRaisesRegex(ValueError,'missing evidence'):self.rerun()
        self.rev['items'][0]['evidence']=['Q1']
        self.ledger['claims'][0]['class']='open'
        self.update(self.rev,'ledger',json.dumps(self.ledger))
        with self.assertRaisesRegex(ValueError,'unresolved evidence'):self.rerun()

    def test_reason_for_partial_or_disagreement(self):
        self.rev['items'][2].update(state='disagree',remaining='No annotation was supplied.')
        self.replace('response','(open)','(disagree)')
        with self.assertRaisesRegex(ValueError,'issue not stated'):self.rerun()
        self.replace('response','An independently produced annotation is unavailable.','No annotation was supplied.')
        self.assertEqual(self.rerun()['disagreements'],['C3'])
        self.rev['items'][2]['state']='partial'
        self.replace('response','(disagree)','(partial)')
        with self.assertRaisesRegex(ValueError,'missing edit'):self.rerun()

    def test_manifest_and_path_integrity(self):
        self.rev['response']['sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'hash changed'):self.rerun()
        self.rev['response']['path']='../out.txt'
        with self.assertRaisesRegex(ValueError,'relative path'):self.rerun()
        self.spec['ledger']['sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'hash changed'):self.compare()

    def test_numeric_anchor_is_mandatory(self):
        del self.rev['items'][1]['numbers']
        with self.assertRaisesRegex(ValueError,'quantitative check'):self.rerun()


if __name__=='__main__':unittest.main()
