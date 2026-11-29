import sys, unittest, tempfile, json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'pipeline'))
import build as b
import v02 as v
class V02Test(unittest.TestCase):
    def test_windows(self):
        self.assertEqual(v.windows('2024-05-01','2026-01-02','historical'),[('2024-05-01','2024-12-31'),('2025-01-01','2025-12-31'),('2026-01-01','2026-01-02')]);self.assertEqual(len(v.windows('2024-05-01','2026-01-02','incremental')),1)
    def test_extraction(self):
        a='We introduce a new benchmark and annotated dataset for AI agents. We evaluate our method on existing datasets. Our main limitation is the small sample. Future work will address this.'
        c,s=v.extract(a);self.assertEqual({x['id'] for x in c},{'benchmark','dataset'});self.assertIn('limitations',s);self.assertIn('future_work',s)
        for x in c:
            e=x['evidence'];self.assertEqual(v.evidence(a,e['start'],e['end']),e)
        self.assertEqual(v.extract('We evaluate on existing benchmarks.')[0],[])
    def test_relevance_and_version(self):
        ds=[{'id':'A5','en':'Bayesian inference','topics':['posterior approximation'],'zh':'贝叶斯','layer':'A'}];cfg={'phrases':{'A5':['Bayesian inference','posterior approximation']}}
        rows=[{'id':'a','title':'Bayesian inference with posterior approximation','abstract':'We develop a new algorithm for Bayesian inference.','authors':['A'],'date':'2025-01-01'}, {'id':'b','title':'Religion and classroom education','abstract':'We investigate student learning.','authors':['B'],'date':'2025-01-01'}, {'id':'c','title':'Bayesian inference with posterior approximation','abstract':'We develop a new algorithm for Bayesian inference.','authors':['A'],'date':'2026-01-01'}]
        v.classify(b,rows,ds,'lexical',cfg);self.assertEqual(rows[0]['relevance']['status'],'accepted_candidate');self.assertEqual(rows[1]['relevance']['status'],'rejected_candidate');self.assertEqual(len(v.version_candidates(b,rows)),1)
        with tempfile.TemporaryDirectory() as t:
            q=v.audit(b,rows,v.version_candidates(b,rows),[],0,3,Path(t));self.assertEqual(q['unique_candidates'],3);self.assertIsNone(q['human_accuracy']);self.assertEqual(len(json.loads((Path(t)/'quarantine.json').read_text())),1)
    def test_scoped_query(self):
        class Fake:
            def get(self,url,p,h):
                self.params=p;calls.append(p);return SimpleNamespace(json=lambda:{'meta':{'count':3,'next_cursor':None},'results':[{'id':'W1','title':'Bayesian inference'}]})
        calls=[];ds=[{'id':'A5'}];args=SimpleNamespace(sources=['openalex'],since='2024-01-01',until='2025-12-31',mode='historical',per_field=20)
        with patch.object(b,'Client',Fake):rows,report,_=v.collect(b,args,{'phrases':{'A5':['Bayesian inference','posterior approximation']}},ds)
        self.assertEqual(len(calls),2);self.assertIn('search.title_and_abstract',calls[0]);self.assertNotIn('sort',calls[0]);self.assertEqual(report[1]['window']['from'],'2025-01-01')
if __name__=='__main__': unittest.main()

class EndToEndTest(unittest.TestCase):
    def test_cli_fixture_and_graph(self):
        import subprocess
        project=Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as t:
            root=Path(t); ds=[{'id':'A5','en':'Bayesian inference','zh':'贝叶斯推断','layer':'A','topics':['posterior approximation']}]
            (root/'ai_research_atlas_data_2026.json').write_text(json.dumps({'domains':ds}),encoding='utf-8')
            def item(id,title,abstract,author):
                return {'title':title,'abstract':abstract,'authors':[author],'doi':'10.1234/'+id,'date':'2025-06-01','sources':[b.provenance('fixture',id,'https://example.invalid/'+id)]}
            rows=[item('a','Bayesian inference with posterior approximation','We introduce a new benchmark for Bayesian inference.','A'),item('b','Bayesian inference with posterior approximation','We develop a new algorithm for Bayesian inference.','A'),item('c','Classroom and religious education','We study classroom education.','B')]
            f=root/'fixture.json';f.write_text(json.dumps(rows),encoding='utf-8');out=root/'stage';audit=root/'audit'
            cp=subprocess.run([sys.executable,str(project/'pipeline/build.py'),'--root',str(root),'--fixture',str(f),'--output',str(out),'--audit-dir',str(audit)],capture_output=True,text=True)
            self.assertEqual(cp.returncode,0,cp.stderr);idx=b.load(out/'index.json');graph=b.load(out/'graph.json');manifest=b.load(out/'manifest.json')
            self.assertEqual(idx['manifest'],graph['manifest']);self.assertEqual(idx['manifest'],manifest);self.assertEqual(manifest['mode'],'offline-test');self.assertEqual(manifest['n_papers'],2);self.assertEqual(manifest['quality']['unique_candidates'],3);self.assertTrue(all('abstract' not in p for p in idx['papers']));self.assertEqual(len(idx['version_candidates']),1);self.assertTrue(any(e['relation']=='possible_version_of' for e in graph['edges']));self.assertEqual(len(b.load(audit/'quarantine.json')),1)
