import unittest,sys
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
from bs4 import BeautifulSoup
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'pipeline'))
import venue_build as v
import venue_recovery as r
REG=v.b.load(ROOT/'pipeline/venues.json');BY={x['id']:x for x in REG['venues']}
class RecoveryTests(unittest.TestCase):
    def test_pmlr_abs_links(self):
        for vid in ('ICML','AISTATS','UAI','COLT'):
            url,pattern=v.conf_lists(BY[vid],2025)[0];s=BeautifulSoup('<div class="paper"><p class="title">A real research title</p><a href="sample25a.html">abs</a></div><a href="sample25b.html">abs</a><a href="https://evil.test/sample25c.html">abs</a><a href="preface.html">abs</a>','html.parser')
            self.assertEqual(v.links_for(s,url,pattern),{url+'sample25a.html':'A real research title',url+'sample25b.html':''})
    def test_missing_title_needs_detail(self):
        s=BeautifulSoup('<h1>Actual research paper</h1><meta name="citation_author" content="Alice Smith"><h4>Abstract</h4><p>We introduce a new algorithm.</p>','html.parser');url,pattern=v.conf_lists(BY['ICML'],2025)[0]
        with patch.object(v,'html',return_value=s):
            p=v.conf_detail(None,BY['ICML'],2025,url+'x.html','',url)
        self.assertEqual(p['title'],'Actual research paper');self.assertIn('algorithm',p['abstract'])
    def test_dblp_exact(self):
        def entry(k,title,book='ICLR',year='2025'):
            return f'<li class="entry inproceedings" data-key="{k}"><cite class="data"><span itemprop="author"><span itemprop="name">Alice Smith</span></span><span class="title">{title}</span><span itemprop="isPartOf">{book}</span><span itemprop="datePublished">{year}</span></cite></li>'
        html=entry('conf/iclr/Smith25','A new machine learning method')+entry('conf/other/Smith25','Other venue paper')+entry('conf/iclr/Smith24','Other year paper',year='2024')+entry('conf/iclr/Workshop25','Workshop article',book='ICLR Workshop')
        toc='https://dblp.org/db/conf/iclr/iclr2025.html';ps=r.dblp_parse(v,BeautifulSoup(html,'html.parser'),BY['ICLR'],2025,toc)
        self.assertEqual(len(ps),1);self.assertEqual(ps[0]['publication_proofs'][0]['proceedings'],toc)
    def test_403_recovery_and_audit(self):
        def backup(vb,client,ven,y,cap,rows,info):rows.extend([{'id':str(i)} for i in range(cap)])
        with patch.object(v,'conference',side_effect=RuntimeError('HTTP 403')),patch.object(r,'dblp',side_effect=backup):
            rows,info=r.collect_one(v,None,BY['ICLR'],'2025-01-01','2025-12-31',10,'historical')
        self.assertEqual(len(rows),10);self.assertEqual(info['status'],'ok');self.assertTrue(info['fallback_used']);self.assertEqual(info['attempts'][0]['status'],'error')
    def test_jmlr_empty_recovery(self):
        with patch.object(v,'journal'),patch.object(r,'official_jmlr',side_effect=lambda vb,c,ven,y,cap,rows,info:rows.extend([{'id':str(i)} for i in range(cap)])):
            rows,info=r.collect_one(v,None,BY['JMLR'],'2025-01-01','2025-12-31',10,'historical')
        self.assertEqual(len(rows),10);self.assertEqual(info['attempts'][0]['status'],'empty')
    def test_jmlr_official_volume(self):
        index=BeautifulSoup('<dl><dt>A real research title</dt><dd><a href="22-0136.html">abs</a></dd></dl>','html.parser')
        detail=BeautifulSoup('<h2>A real research title</h2><meta name="citation_author" content="Alice Smith"><h3>Abstract</h3><p>We introduce a new algorithm.</p>','html.parser')
        rows=[];info={}
        with patch.object(v,'html',side_effect=[index,detail]):r.official_jmlr(v,None,BY['JMLR'],2025,1,rows,info)
        self.assertEqual(len(rows),1);self.assertEqual(rows[0]['publication_proofs'][0]['volume'],26)
    def test_failed_source_not_green(self):
        a={'venue_id':'ICML','status':'ok','cap_reached':True,'received':10,'cap':10};b={'venue_id':'ICLR','status':'error','cap_reached':False,'received':0,'cap':10}
        self.assertEqual(r.completeness([a,b])['status'],'incomplete');self.assertEqual(r.completeness([a])['status'],'pass');self.assertEqual(r.completeness([])['status'],'incomplete')
    def test_enrichment_does_not_alter_proof(self):
        p={'title':'A Bayesian learning method','date':'2025','authors':['Alice Smith'],'sources':[],'publication_proofs':[{'venue_id':'ICML'}]};w={'id':'https://openalex.org/W1','title':p['title'],'publication_date':'2025-01-01','authorships':[{'author':{'display_name':'Alice Smith'}}],'is_retracted':False,'abstract_inverted_index':{'Hello':[0]}}
        c=SimpleNamespace(get=lambda *a,**k:SimpleNamespace(json=lambda:{'results':[w]}));x=r.enrich_missing(v,c,[p]);self.assertEqual(x['matched'],1);self.assertEqual(p['abstract'],'Hello');self.assertEqual(p['publication_proofs'],[{'venue_id':'ICML'}])
    def test_stats_uncertain_retained(self):
        p={'relevance':{'status':'rejected_candidate'},'publication_proofs':[v.proof(BY['AOS'],'https://openalex.org/W1',2025,'test')]};v.gate([p],REG);self.assertEqual(p['relevance']['status'],'review')
if __name__=='__main__':unittest.main()
