import copy, json, subprocess, sys, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'pipeline'))
import venue_build as v
import build as b
from bs4 import BeautifulSoup
REG=b.load(ROOT/'pipeline/venues.json');BY={x['id']:x for x in REG['venues']}

def work():
    return {'id':'https://openalex.org/W123','title':'Bayesian inference for latent variable models','doi':'https://doi.org/10.1/a','publication_date':'2025-03-01','is_retracted':False,'is_paratext':False,'type':'article','primary_location':{'version':'publishedVersion','source':{'id':'https://openalex.org/S123','display_name':BY['JMLR']['name'],'type':'journal','issn':['1532-4435']}},'authorships':[{'author':{'display_name':'Test Author'}}]}
class VenueTest(unittest.TestCase):
    def test_registry(self):
        self.assertEqual(len(BY),len(REG['venues']));self.assertTrue(all(x.get('adapter') for x in BY.values() if x['enabled']));self.assertFalse(BY['AAAI']['enabled'])
    def test_issn_check_digits(self):
        for v0 in BY.values():
            for issn in v0.get('issns',[]):
                x=issn.replace('-','');check=(11-sum(int(a)*(8-i) for i,a in enumerate(x[:7]))%11)%11;self.assertEqual(x[7],'X' if check==10 else str(check),v0['id'])
    def test_journal_strict(self):
        a=work();self.assertIsNotNone(v.validate_journal(a,BY['JMLR'],'2025-01-01','2025-12-31'))
        for key,value in [('is_retracted',True),('is_paratext',True),('type','preprint'),('doi','10.48550/arxiv.2501.00001'),('title','Editorial: news'),('publication_date','2024-01-01')]:
            c=copy.deepcopy(a);c[key]=value;self.assertIsNone(v.validate_journal(c,BY['JMLR'],'2025-01-01','2025-12-31'),key)
        for key,val in [('version','submittedVersion'),('version','acceptedVersion')]:
            c=copy.deepcopy(a);c['primary_location'][key]=val;self.assertIsNone(v.validate_journal(c,BY['JMLR'],'2025-01-01','2025-12-31'))
        c=copy.deepcopy(a);c['primary_location']['source']['issn']=['0000-0000'];self.assertIsNone(v.validate_journal(c,BY['JMLR'],'2025-01-01','2025-12-31'))
    def test_official_path(self):
        u,p=v.conf_lists(BY['ICML'],2025)[0];s=BeautifulSoup('<a href="/v267/paper.html">A valid research title</a><a href="/v292/workshop.html">A workshop paper</a><a href="https://evil.example/v267/b.html">A false paper</a><a href="/v267/preface.html">Preface to the volume</a>','html.parser');self.assertEqual(list(v.links_for(s,u,p)),['https://proceedings.mlr.press/v267/paper.html'])
        u,p=v.conf_lists(BY['ACL'],2025)[0];s=BeautifulSoup('<a href="/2025.acl-long.1/">A real paper</a><a href="/2025.acl-long.0/">Volume front matter</a><a href="/2025.findings-acl.1/">Findings paper</a>','html.parser');self.assertEqual(len(v.links_for(s,u,p)),1)
        self.assertEqual(v.conf_lists(BY['ICCV'],2024),[])
    def test_openreview_acceptance(self):
        def note(i,venue):return {'id':i,'content':{'venueid':{'value':venue},'venue':{'value':'ICLR 2025 Poster'},'title':{'value':'Bayesian inference for AI'},'authors':{'value':['A']}}}
        class Fake:
            def get(self,*args,**kwargs):return SimpleNamespace(json=lambda:{'notes':[note('accepted','ICLR.cc/2025/Conference'),note('rejected','ICLR.cc/2025/Conference/Rejected')],'count':2})
        rows=[];info={};v.conference(Fake(),BY['ICLR'],2025,5,rows,info);self.assertEqual(len(rows),1);self.assertEqual(rows[0]['publication_proofs'][0]['venue_id'],'ICLR')
    def test_proof_merge_and_gate(self):
        a=v.validate_journal(work(),BY['JMLR'],'2025-01-01','2025-12-31');self.assertEqual(len(v.merge([a,copy.deepcopy(a)])),1)
        row=v.merge([a])[0];row['relevance']={'status':'review'};v.gate([row],REG);self.assertEqual(row['relevance']['status'],'accepted_candidate')
        row['publication_proofs']=[];v.gate([row],REG);self.assertEqual(row['relevance']['status'],'rejected_candidate')
    def test_cli_and_graph(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);(root/'ai_research_atlas_data_2026.json').write_text(json.dumps({'domains':[{'id':'A5','en':'Bayesian inference','zh':'贝叶斯','layer':'A','topics':['posterior approximation']}]}))
            row=v.validate_journal(work(),BY['JMLR'],'2025-01-01','2025-12-31');row['abstract']='We introduce a new algorithm for Bayesian inference.'
            f=root/'fixture.json';b.dump(f,[row]);out=root/'stage';audit=root/'audit';cmd=[sys.executable,str(ROOT/'pipeline/venue_build.py'),'--root',str(root),'--since','2025-01-01','--until','2025-12-31','--classifier','lexical','--fixture',str(f),'--output',str(out),'--audit-dir',str(audit)]
            cp=subprocess.run(cmd,capture_output=True,text=True);self.assertEqual(cp.returncode,0,cp.stderr);i=b.load(out/'index.json');g=b.load(out/'graph.json');self.assertEqual(i['manifest']['pipeline_version'],v.VERSION);self.assertEqual(i['manifest']['mode'],'offline-test');self.assertEqual(i['manifest'],g['manifest']);self.assertEqual(i['manifest']['n_venues'],1);self.assertTrue(any(e['relation']=='published_at' for e in g['edges']));self.assertNotIn('abstract',i['papers'][0]);self.assertEqual(i['papers'][0]['publication_proofs'][0]['venue_id'],'JMLR')
if __name__=='__main__':unittest.main()
