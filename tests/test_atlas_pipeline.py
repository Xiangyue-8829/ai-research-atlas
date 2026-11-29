import sys, unittest, tempfile, json
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'pipeline'))
import build as b

class PipelineTest(unittest.TestCase):
    def test_normalizers(self):
        self.assertEqual(b.doi('https://doi.org/10.1234/AbC'),'10.1234/abc')
        self.assertEqual(b.arxiv_id('https://arxiv.org/abs/2601.12345v2'),'2601.12345')
        self.assertEqual(b.abstract_from_index({'b':[1],'a':[0,2]}),'a b a')
    def test_sources(self):
        oa=b.openalex_record({'id':'https://openalex.org/W1','title':'Test','doi':'https://doi.org/10.48550/arXiv.2601.12345','abstract_inverted_index':{'We':[0],'test':[1]},'authorships':[{'author':{'display_name':'A'},'institutions':[{'id':'I1','display_name':'Test institute'}]}]},'q')
        self.assertEqual(oa['arxiv_id'],'2601.12345'); self.assertEqual(oa['abstract'],'We test'); self.assertEqual(oa['institutions'][0]['id'],'I1')
        xml='''<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom"><entry><id>http://arxiv.org/abs/2601.12345v2</id><title>Test</title><summary>We test</summary><published>2026-01-01T00:00:00Z</published><author><name>A</name></author><arxiv:doi>10.1234/XYZ</arxiv:doi></entry></feed>'''
        self.assertEqual(b.arxiv_records(xml,'q')[0]['doi'],'10.1234/xyz')
        self.assertEqual(b.openreview_record({'id':'abc','content':{'title':{'value':'Test'},'authors':{'value':['A']}}},'venue')['title'],'Test')
    def test_dedup_classify_graph(self):
        domains=[{'id':'A5','en':'Probabilistic Bayesian ML','zh':'贝叶斯','layer':'A','topics':['Bayesian inference','posterior approximation'],'methods':['MCMC']},{'id':'E2','en':'Evaluation Benchmarks','zh':'评测','layer':'E','topics':['benchmark','evaluation metrics']}]
        source=lambda s,i:b.provenance(s,i,'https://example.invalid/'+i)
        title='A scalable Bayesian inference algorithm for posterior approximation'
        rows=[b.paper(title,'We propose a novel algorithm for Bayesian inference. Future work will address calibration. Code: https://github.com/test/example',['Test Author'],doi='10.1234/a',date='2026-01-01',openalex_id='W1',sources=[source('openalex','W1')]),b.paper(title,'',['Test Author'],doi='10.1234/a',date='2026-01-01',arxiv_id='2601.12345',sources=[source('arxiv','2601.12345')]),b.paper('A benchmark for evaluation of research systems','We introduce a new benchmark and test evaluation metrics.',['Other Author'],doi='10.1234/b',date='2026-01-01',openalex_id='W2',references=['W1'],sources=[source('openalex','W2')])]
        rows=b.deduplicate(rows); self.assertEqual(len(rows),2); b.classify(rows,domains,'lexical'); self.assertIn('algorithm',[x['id'] for x in rows[0]['contributions']]); self.assertTrue(rows[0]['open_problem_candidate']); self.assertTrue(rows[0]['fields']); self.assertEqual(rows[0]['repositories'],['https://github.com/test/example'])
        args=SimpleNamespace(fixture=True,classifier='lexical',since='2026-01-01',until='2026-12-31'); idx,graph=b.outputs(rows,domains,[],[],args)
        self.assertEqual(idx['manifest']['n_papers'],2); self.assertEqual(idx['manifest']['mode'],'offline-test'); self.assertFalse(any('abstract' in r for r in idx['papers'])); self.assertTrue(any(e['relation']=='cites' for e in graph['edges'])); self.assertTrue(any(c['contribution']=='benchmark' for c in idx['matrix']))
        merged=b.deduplicate(idx['papers']); b.classify(merged,domains,'lexical'); self.assertEqual(len(merged),2); self.assertTrue(all(r['contributions'] for r in merged))
    def test_conflicting_doi(self):
        kw={'title':'A long identical title for testing duplicate identification','authors':['Test Author'],'date':'2026-01-01','sources':[b.provenance('test','1','https://example.invalid')]}
        self.assertEqual(len(b.deduplicate([dict(kw,doi='10.1/a'),dict(kw,doi='10.1/b')])),2)
if __name__=='__main__': unittest.main()
