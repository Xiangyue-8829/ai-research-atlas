#!/usr/bin/env python3
"""Atlas literature ingestion. Public output contains metadata, not abstracts or full text."""
import argparse, collections, datetime as dt, hashlib, json, math, os, re, sys, time, unicodedata
from pathlib import Path
import xml.etree.ElementTree as ET
from urllib.parse import unquote
import requests
import v02
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

ROOT = Path(__file__).resolve().parents[1]
NOW = dt.datetime.now(dt.timezone.utc)
STAMP = NOW.isoformat(timespec='seconds')
RULE_VERSION = 'atlas-candidates-1.0'
CONTRIBUTIONS = {
 'theory': ('Theory', '理论', r'\b(?:we (?:prove|establish|derive) (?:a |new |the )?(?:theorem|bound|guarantee|convergence)|we provide (?:a |new )?theoretical (?:analysis|guarantees)|we prove that)\b'),
 'model': ('Model & Architecture', '模型与架构', r'\b(?:we (?:propose|introduce|present|develop) (?:a |an |our )?(?:novel |new )?(?:model|architecture|network)|a new architecture)\b'),
 'algorithm': ('Algorithm & Method', '算法与方法', r'\b(?:we (?:propose|introduce|present|develop|design) (?:a |an |our )?(?:novel |new |efficient |scalable )?(?:algorithm|method|approach|estimator|inference procedure|optimization framework))\b'),
 'paradigm': ('Learning Paradigm', '学习范式', r'\bwe (?:propose|introduce|present) (?:a |an )?(?:new |novel )?(?:learning paradigm|training paradigm|learning framework|training strategy)\b'),
 'dataset': ('Dataset', '数据集', r'\b(?:we (?:release|introduce|present|construct|curate|collect) (?:a |an |our )?(?:new |large-scale |novel )?(?:dataset|corpus|data set)|we release .{0,40} dataset)\b'),
 'benchmark': ('Benchmark', '评测基准', r'\b(?:we (?:introduce|present|propose|release|construct|develop) (?:a |an |our )?(?:novel |new |comprehensive )?(?:benchmark|benchmarking suite)|we introduce .{0,50} benchmark)\b'),
 'evaluation': ('Evaluation Methodology', '评价方法', r'\bwe (?:propose|introduce|develop|present) (?:a |an |our )?(?:new |novel )?(?:evaluation metric|evaluation protocol|evaluation framework|assessment method|scoring method)\b'),
 'empirical': ('Empirical Study', '实证研究', r'\b(?:we (?:conduct|perform|present) (?:a |an )?(?:large-scale |systematic |comprehensive )?(?:empirical study|empirical analysis|empirical investigation)|our empirical study)\b'),
 'analysis': ('Interpretability & Analysis', '可解释性与机制分析', r'\bwe (?:investigate|analyze|examine|study|characterize) (?:the )?(?:internal mechanisms|internal representations|mechanisms|interpretability|learned representations)\b'),
 'system': ('System & Framework', '系统与框架', r'\bwe (?:build|implement|introduce|present|develop) (?:a |an |our )?(?:new |novel |distributed |efficient )?(?:system|software framework|toolkit|platform|library)\b'),
 'applied': ('Applied Research', '应用研究', r'\bwe (?:apply|adapt|deploy) .{1,80} (?:to|for) (?:clinical|medical|scientific|industrial|robotic|real-world|financial|biological)\b'),
 'survey': ('Survey & Taxonomy', '综述与分类体系', r'\b(?:we (?:provide|present|introduce|propose) (?:a |an )?(?:comprehensive |systematic |new )?(?:survey|taxonomy|systematic review)|this (?:survey|review) (?:provides|presents))\b')
}
GAP = re.compile(r'\b(?:future (?:work|research)|remains? (?:an? )?(?:open|unresolved|challenging)|open (?:problem|question|challenge)|a major limitation|limitations? of our|we leave .{0,50} for future)\b',re.I)
REPO = re.compile(r'https?://github\.com/([\w.-]+)/([\w.-]+)',re.I)

def load(p): return json.loads(Path(p).read_text(encoding='utf-8'))
def dump(p,obj):
    p=Path(p); p.parent.mkdir(parents=True,exist_ok=True)
    tmp=p.with_suffix(p.suffix+'.tmp'); tmp.write_text(json.dumps(obj,ensure_ascii=False,separators=(',',':'))+'\n',encoding='utf-8'); tmp.replace(p)
def clean(s): return ' '.join(str(s or '').split())
def norm(s): return ' '.join(re.findall(r'[^\W_]+',unicodedata.normalize('NFKC',s).casefold()))
def doi(s): return re.sub(r'^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)','',unquote(str(s or '')).strip(),flags=re.I).lower().rstrip('/')
def arxiv_id(s):
    s=re.sub(r'^(?:https?://(?:www\.)?arxiv\.org/(?:abs|pdf)/|arxiv:)','',str(s or ''),flags=re.I).removesuffix('.pdf').strip()
    s=re.sub(r'v\d+$','',s); return s if re.fullmatch(r'(?:\d{4}\.\d{4,5}|[a-zA-Z.-]+/\d{7})',s) else ''
def unique(items): return list(dict.fromkeys(x for x in items if x))
def iso_ms(x): return dt.datetime.fromtimestamp(x/1000,dt.timezone.utc).date().isoformat() if x else ''
def year(s):
    try: return int(str(s)[:4])
    except (ValueError,TypeError): return None

def abstract_from_index(idx):
    return ' '.join(w for _,w in sorted((pos,w) for w,positions in (idx or {}).items() for pos in positions))
def provenance(source,id,url,query=None): return {'source':source,'id':id,'url':url,'retrieved_at':STAMP,'query':query}

def paper(title='',abstract='',authors=None,**kw):
    return dict(title=clean(title),abstract=clean(abstract),authors=authors or [],**kw)

def openalex_record(w,q):
    loc=w.get('primary_location') or {}; source=loc.get('source') or {}; d=doi(w.get('doi')); ids=w.get('ids') or {}
    ar=arxiv_id(d.split('10.48550/arxiv.',1)[1]) if d.startswith('10.48550/arxiv.') else ''
    if not ar:
        for l in w.get('locations') or []:
            ar=arxiv_id(l.get('landing_page_url')); 
            if ar: break
    authorships=w.get('authorships') or []
    inst={i['id']:{'id':i['id'],'name':i.get('display_name'),'country':i.get('country_code')} for a in authorships for i in (a.get('institutions') or []) if i.get('id')}
    return paper(w.get('title') or w.get('display_name'),abstract_from_index(w.get('abstract_inverted_index')),[a.get('author',{}).get('display_name','') for a in authorships],doi=d,arxiv_id=ar,openalex_id=w['id'],date=w.get('publication_date'),venue=source.get('display_name'),url=loc.get('landing_page_url') or w['id'],citations=w.get('cited_by_count'),institutions=list(inst.values()),external_topics=[t.get('display_name') for t in (w.get('topics') or []) if t.get('display_name')],references=w.get('referenced_works') or [],sources=[provenance('openalex',w['id'],w['id'],q)])

def arxiv_records(xml,q):
    ns={'a':'http://www.w3.org/2005/Atom','x':'http://arxiv.org/schemas/atom'}; root=ET.fromstring(xml); result=[]
    if root.tag != '{http://www.w3.org/2005/Atom}feed': raise ValueError('Unexpected arXiv response')
    for e in root.findall('a:entry',ns):
        def t(path): return e.findtext(path,default='',namespaces=ns)
        url=t('a:id').replace('http://','https://'); aid=arxiv_id(url)
        if not aid: raise ValueError('Invalid arXiv entry / API error')
        result.append(paper(t('a:title'),t('a:summary'),[a.findtext('a:name',default='',namespaces=ns) for a in e.findall('a:author',ns)],doi=doi(t('x:doi')),arxiv_id=aid,date=t('a:published')[:10],venue='arXiv',url='https://arxiv.org/abs/'+aid,external_topics=[c.attrib.get('term') for c in e.findall('a:category',ns)],code_text=t('x:comment'),sources=[provenance('arxiv',aid,url,q)]))
    return result

def openreview_record(n,venue):
    c=n.get('content') or {}
    def v(k,default=''):
        val=c.get(k,default); return val.get('value',default) if isinstance(val,dict) else val
    id=n['id']; url='https://openreview.net/forum?id='+id
    return paper(v('title'),v('abstract'),v('authors',[]),doi=doi(v('doi')),date=iso_ms(n.get('pdate') or n.get('cdate')),venue=v('venue') or venue,url=url,openreview_id=id,external_topics=v('keywords',[]),sources=[provenance('openreview',id,url,venue)])

class Client:
    def __init__(self): self.session=requests.Session(); self.last_arxiv=0
    def get(self,url,params=None,headers=None,arxiv=False):
        for attempt in range(3):
            if arxiv:
                time.sleep(max(0,3.2-(time.monotonic()-self.last_arxiv))); self.last_arxiv=time.monotonic()
            try:
                r=self.session.get(url,params=params,headers={'User-Agent':'AI-Research-Atlas/1.0 (+https://github.com/Xiangyue-8829/ai-research-atlas)',**(headers or {})},timeout=45)
                if r.status_code in (429,500,502,503,504):
                    wait=r.headers.get('Retry-After',''); time.sleep(min(60,int(wait)) if wait.isdigit() else 2**attempt*3); continue
                if r.status_code!=200: raise RuntimeError(f'{url} HTTP {r.status_code}')
                return r
            except (requests.ConnectionError,requests.Timeout):
                if attempt==2: raise RuntimeError(f'Network unavailable: {url}') from None
                time.sleep(2**attempt)
        raise RuntimeError(f'Retry budget exhausted: {url}')

def collect(args,cfg,domains):
    client=Client(); out=[]; report=[]
    def run(source,query,fn):
        try:
            r=fn(); out.extend(r); report.append({'source':source,'query':query,'status':'ok','received':len(r)})
        except Exception as e:
            report.append({'source':source,'query':query,'status':'error','error':str(e)[:200],'received':0}); print(f'WARNING {source} {query}: {str(e)[:200]}',file=sys.stderr)
    if 'openalex' in args.sources:
        key=os.getenv('OPENALEX_API_KEY',''); headers={'Authorization':'Bearer '+key} if key else {}; 
        for d in domains:
            q=cfg['queries'].get(d['id'],d['en'])
            def fetch(q=q):
                rows=[]; cursor='*'; remaining=args.per_field
                while remaining>0 and cursor:
                    if rows and not key: break
                    p={'search':q,'filter':f'from_publication_date:{args.since},to_publication_date:{args.until}','per_page':min(200,remaining),'cursor':cursor,'sort':'publication_date:desc'}
                    data=client.get('https://api.openalex.org/works',p,headers).json(); batch=data['results']; rows.extend(openalex_record(w,q) for w in batch); remaining-=len(batch); cursor=(data.get('meta') or {}).get('next_cursor') if batch else None
                return rows
            run('openalex',q,fetch)
    if 'arxiv' in args.sources:
        cats=' OR '.join('cat:'+c for c in cfg['arxiv_categories']); q=f'({cats}) AND submittedDate:[{args.since.replace("-","")}0000 TO {args.until.replace("-","")}2359]'
        def fetch_arxiv():
            rows=[]
            for start in range(0,args.arxiv_limit,100):
                b=arxiv_records(client.get('https://export.arxiv.org/api/query',{'search_query':q,'start':start,'max_results':min(100,args.arxiv_limit-start),'sortBy':'submittedDate','sortOrder':'descending'},arxiv=True).content,q); rows.extend(b)
                if len(b)<min(100,args.arxiv_limit-start): break
            return rows
        run('arxiv',q,fetch_arxiv)
    if 'openreview' in args.sources:
        for venue in cfg['openreview_venues']:
            def fetch_or(venue=venue):
                rows=[]
                for offset in range(0,args.openreview_limit,100):
                    limit=min(100,args.openreview_limit-offset)
                    data=client.get('https://api2.openreview.net/notes',{'content.venueid':venue,'limit':limit,'offset':offset}).json(); batch=data['notes']; rows.extend(openreview_record(n,venue) for n in batch)
                    if len(batch)<limit: break
                return rows
            run('openreview',venue,fetch_or)
    return out,report,client

# Exact persistent IDs first. Conservative title+first author+near year fallback only when no conflicting DOI/arXiv IDs.
def deduplicate(rows):
    parent=list(range(len(rows))); keys={}; title_groups=collections.defaultdict(list)
    def find(x):
        while parent[x]!=x: parent[x]=parent[parent[x]]; x=parent[x]
        return x
    def union(i,j):
        a,b=find(i),find(j)
        if a!=b: parent[b]=a
    for i,r in enumerate(rows):
        for k in ('doi','arxiv_id','openalex_id','openreview_id','id'):
            if r.get(k):
                key=(k,r[k]);
                if key in keys: union(i,keys[key])
                else: keys[key]=i
        if r.get('title') and r.get('authors') and r.get('date'):
            t=norm(r['title']); a=norm(r['authors'][0]); y=year(r['date'])
            if len(t)>25 and a and y:
                for j in title_groups[t,a]:
                    other=rows[j]
                    conflict=any(r.get(k) and other.get(k) and r[k]!=other[k] for k in ('doi','arxiv_id'))
                    if not conflict and abs(y-(year(other['date']) or -9999))<=1: union(i,j)
                title_groups[t,a].append(i)
    groups=collections.defaultdict(list)
    for i,r in enumerate(rows): groups[find(i)].append(r)
    merged=[]
    for g in groups.values():
        # Prefer fresh metadata and OpenAlex bibliometric fields; abstract may come from another source.
        ordered=sorted(g,key=lambda r: (bool(r.get('abstract')),bool(r.get('openalex_id')),bool(r.get('sources'))),reverse=True)
        base={}
        for k in ('title','authors','doi','arxiv_id','openalex_id','openreview_id','date','venue','url','citations','abstract','code_text'):
            choices=[r[k] for r in ordered if r.get(k) is not None and r.get(k)!='' and r.get(k)!=[]]
            if choices: base[k]=choices[0]
        for k in ('date','venue','citations','url'):
            choices=[r[k] for r in ordered if r.get('openalex_id') and r.get(k) is not None and r.get(k)!='']
            if choices: base[k]=choices[0]
        for k in ('external_topics','references','repositories'):
            base[k]=unique(x for r in g for x in (r.get(k) or []))
        base['institutions']=list({x['id']:x for r in g for x in r.get('institutions',[]) if x.get('id')}.values())
        sources={}
        for r in g:
            for s in r.get('sources',[]):
                key=(s['source'],s['id'],s.get('query')); prev=sources.get(key)
                if not prev or s.get('retrieved_at','')>=prev.get('retrieved_at',''): sources[key]=s
        base['sources']=list(sources.values())
        old=next((r for r in g if r.get('id')),None)
        if old:
            base['id']=old['id']
            for k in ('fields','contributions','open_problem_candidate','classification','contribution_review','field_review','relevance','research_signals'):
                if k in old: base[k]=old[k]
        else:
            key=next((base.get(k) for k in ('doi','arxiv_id','openalex_id','openreview_id') if base.get(k)),norm(base.get('title',''))+str(base.get('authors')))
            base['id']='p-'+hashlib.sha256(key.encode()).hexdigest()[:20]
        merged.append(base)
    return merged

def classify(rows,domains,mode):
    fresh=[r for r in rows if 'abstract' in r or 'fields' not in r];
    if not fresh: return
    profiles=[' '.join([d['en']]*3+list(d.get('topics',[]))*2+list(d.get('methods',[]))) for d in domains]
    texts=[' '.join([r.get('title','')]*3+[r.get('abstract','')]+[str(x) for x in r.get('external_topics',[]) if x]) for r in fresh]
    vectorizer=TfidfVectorizer(stop_words='english',ngram_range=(1,2),sublinear_tf=True,max_features=80000)
    m=vectorizer.fit_transform(profiles+texts); lexical=cosine_similarity(m[len(profiles):],m[:len(profiles)])
    if mode=='hybrid':
        from sentence_transformers import SentenceTransformer
        model=SentenceTransformer('sentence-transformers/all-MiniLM-L6-v2')
        a=model.encode(profiles,normalize_embeddings=True,show_progress_bar=False); b=model.encode(texts,normalize_embeddings=True,show_progress_bar=False)
        semantic=b@a.T
    for i,r in enumerate(fresh):
        scores=lexical[i] if mode=='lexical' else .45*lexical[i]+.55*semantic[i].clip(0,1)
        ranked=sorted(range(len(domains)),key=lambda j:scores[j],reverse=True)
        threshold=.035 if mode=='lexical' else .20; top=float(scores[ranked[0]])
        r['fields']=[{'id':domains[j]['id'],'score':round(float(scores[j]),4),'status':'candidate'} for j in ranked[:3] if scores[j]>=threshold and scores[j]>=.65*top]
        a=r.get('abstract',''); r['contributions']=[{'id':k,'status':'candidate','basis':'abstract phrase'} for k,(_,_,pattern) in CONTRIBUTIONS.items() if re.search(pattern,a,re.I)]
        r['open_problem_candidate']=bool(GAP.search(a)); r['classification']={'version':RULE_VERSION,'method':mode,'abstract_available':bool(a),'review_status':'unreviewed'}
        r['repositories']=unique((r.get('repositories') or [])+['https://github.com/'+owner+'/'+repo.removesuffix('.git').rstrip('.') for owner,repo in REPO.findall(a+' '+r.get('code_text','')) if owner not in ('topics','orgs','search') and repo not in ('repositories','issues')])
        # Manual annotations survive reclassification and take precedence in the public views.
        for review,key in [('field_review','fields'),('contribution_review','contributions')]:
            if review in r: r[key]=r[review]

def enrich_repos(rows,client,cfg,previous):
    repos={r['url']:r for r in previous}; urls=sorted({u for r in rows for u in r.get('repositories',[])})
    token=os.getenv('GITHUB_TOKEN',''); headers={'Authorization':'Bearer '+token} if token else {}
    # Refresh known metadata only after a week; never infer a paper association from repo popularity.
    todo=[u for u in urls if u not in repos or repos[u].get('retrieved_at','')[:10] < (NOW-dt.timedelta(days=7)).date().isoformat()][:cfg['github_limit']]
    errors=0
    for u in todo:
        try:
            data=client.get(u.replace('https://github.com/','https://api.github.com/repos/'),headers=headers).json()
            repos[u]={'url':u,'canonical_url':data.get('html_url'),'stars':data.get('stargazers_count'),'forks':data.get('forks_count'),'license':(data.get('license') or {}).get('spdx_id'),'retrieved_at':STAMP}
        except Exception as e:
            errors+=1; print(f'WARNING repository metadata {u}: {str(e)[:150]}',file=sys.stderr)
    return [repos[u] for u in urls if u in repos],{'source':'github','status':'partial' if errors else 'ok','attempted':len(todo),'errors':errors}

def apply_reviews(rows,path,domains):
    if not path.exists(): return
    reviews=load(path); domain_ids={d['id'] for d in domains}; ids={r['id']:r for r in rows}
    for pid,ann in reviews.items():
        if pid not in ids: continue
        for key,valid,field in [('field_ids',domain_ids,'field_review'),('contribution_ids',set(CONTRIBUTIONS),'contribution_review')]:
            if key in ann:
                if any(x not in valid for x in ann[key]): raise ValueError(f'Invalid manual annotation for {pid}')
                ids[pid][field]=[{'id':x,'status':'reviewed','basis':ann.get('basis','editorial review')} for x in unique(ann[key])]; ids[pid]['fields' if field=='field_review' else 'contributions']=ids[pid][field]

def outputs(rows,domains,repos,report,args):
    # Do not persist abstracts, source comments or raw full text in a public repository.
    for r in rows:
        r.pop('abstract',None); r.pop('code_text',None)
        r['year']=year(r.get('date')); r.setdefault('fields',[]); r.setdefault('contributions',[])
    rows.sort(key=lambda r:(r.get('date') or '',r['id']),reverse=True)
    fields=collections.Counter(); matrix=collections.Counter(); years=collections.Counter(); field_years=collections.Counter(); contributions=collections.Counter(); institutions=collections.Counter()
    for r in rows:
        f={x['id'] for x in r['fields']}; c={x['id'] for x in r['contributions']}; fields.update(f); contributions.update(c)
        matrix.update((a,b) for a in f for b in c)
        if r['year']: years[r['year']]+=1; field_years.update((a,r['year']) for a in f)
        institutions.update(i['id'] for i in r.get('institutions',[]))
    allfields=[{'id':d['id'],'en':d['en'],'zh':d['zh'],'layer':d['layer'],'count':fields[d['id']]} for d in domains]
    cats=[{'id':k,'en':v[0],'zh':v[1],'count':contributions[k]} for k,v in CONTRIBUTIONS.items()]
    manifest={'schema_version':'1.0','generated_at':STAMP,'mode':'offline-test' if args.fixture else 'live-api','coverage':'Capped, search-selected corpus; counts are not estimates of the full AI literature. Multi-label counts can exceed unique papers. OpenReview venue samples are not restricted to the rolling publication date.','classifier':args.classifier,'source_report':report,'query_window':{'from':args.since,'to':args.until},'n_papers':len(rows),'n_with_fields':sum(bool(r['fields']) for r in rows),'n_with_contributions':sum(bool(r['contributions']) for r in rows),'n_open_problem_candidates':sum(bool(r.get('open_problem_candidate')) for r in rows)}
    index={'manifest':manifest,'fields':allfields,'contribution_types':cats,'matrix':[{'field':a,'contribution':b,'count':n} for (a,b),n in sorted(matrix.items())],'years':[{'year':y,'count':n} for y,n in sorted(years.items())],'field_years':[{'field':a,'year':y,'count':n} for (a,y),n in sorted(field_years.items())],'papers':rows,'repositories':repos}
    nodes={}; edges=[]
    def node(id,type,label,**kw): nodes[id]={'id':id,'type':type,'label':label,**kw}
    def edge(a,b,relation,source,**kw): edges.append({'source':a,'target':b,'relation':relation,'evidence':source,**kw})
    for d in allfields: node(d['id'],'field',d['en'])
    for c in cats: node('contribution:'+c['id'],'contribution',c['en'])
    oa={r['openalex_id']:r['id'] for r in rows if r.get('openalex_id')}
    for r in rows: node(r['id'],'paper',r['title'],url=r.get('url'))
    for r in rows:
        pid=r['id']; source=[{'source':s['source'],'id':s['id'],'url':s['url']} for s in r.get('sources',[])]; 
        for f in r['fields']: edge(pid,f['id'],'classified_as',source,status=f['status'],score=f.get('score'))
        for c in r['contributions']: edge(pid,'contribution:'+c['id'],'contribution_candidate' if c['status']=='candidate' else 'contributes',source,status=c['status'],claim_evidence=c.get('evidence'))
        for i in r.get('institutions',[]): node(i['id'],'institution',i.get('name') or i['id']); edge(pid,i['id'],'author_affiliation',source)
        for u in r.get('repositories',[]): node(u,'repository',u.split('github.com/')[-1]); edge(pid,u,'mentions_repository',source,status='candidate')
        for ref in r.get('references',[]):
            if ref in oa and oa[ref]!=pid: edge(pid,oa[ref],'cites',source)
    return index,{'manifest':manifest,'nodes':list(nodes.values()),'edges':edges}

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--mode',choices=['historical','incremental'],default='incremental'); ap.add_argument('--audit-dir',type=Path); ap.add_argument('--root',type=Path,default=ROOT); ap.add_argument('--config',type=Path); ap.add_argument('--since'); ap.add_argument('--until',default=NOW.date().isoformat()); ap.add_argument('--per-field',type=int); ap.add_argument('--arxiv-limit',type=int); ap.add_argument('--openreview-limit',type=int); ap.add_argument('--sources',default='openalex,arxiv'); ap.add_argument('--classifier',choices=['lexical','hybrid'],default='lexical'); ap.add_argument('--fixture',type=Path,help='Offline normalized synthetic fixture. Never publish.'); ap.add_argument('--output',type=Path); ap.add_argument('--github',action='store_true'); args=ap.parse_args()
    cfg=load(args.config or ROOT/'pipeline/config.json');
    if args.mode=='historical' and not args.since: ap.error('historical requires --since')
    args.since=args.since or (NOW-dt.timedelta(days=cfg['default_days'])).date().isoformat(); args.per_field=cfg['per_field'] if args.per_field is None else args.per_field; args.arxiv_limit=cfg['arxiv_limit'] if args.arxiv_limit is None else args.arxiv_limit; args.openreview_limit=cfg['openreview_limit'] if args.openreview_limit is None else args.openreview_limit; args.sources=args.sources.split(',')
    if any(s not in {'openalex','arxiv','openreview'} for s in args.sources): ap.error('unknown source')
    if dt.date.fromisoformat(args.since)>dt.date.fromisoformat(args.until): ap.error('invalid date window')
    if min(args.per_field,args.arxiv_limit,args.openreview_limit)<1: ap.error('limits must be positive')
    if args.per_field>200 or args.arxiv_limit>500 or args.openreview_limit>200: ap.error('per run limits: per-field 200, arxiv 500, openreview 200')
    if len(v02.windows(args.since,args.until,args.mode))>5: ap.error('maximum five calendar years per run')
    domains=load(args.root/'ai_research_atlas_data_2026.json')['domains']; output=args.output or args.root/'staging/research'
    if args.fixture and (not args.output or output.resolve()==(args.root/'data/research').resolve()): ap.error('fixture requires a separate --output directory')
    prev=load(output/'index.json') if (output/'index.json').exists() and not args.fixture else {'papers':[],'repositories':[]}
    if prev.get('manifest',{}).get('mode')=='offline-test': raise SystemExit('Refusing to reuse a synthetic index')
    if args.fixture: rows=load(args.fixture); report=[{'source':'synthetic','status':'test','received':len(rows)}]; client=None
    else: rows,report,client=v02.collect(sys.modules[__name__],args,cfg,domains)
    audit_path=args.audit_dir or output.parent/'research-audit'
    dump(audit_path/'source-report.json',report)
    rows=[r for r in rows if r.get('title') and r.get('sources')]
    if not rows: raise SystemExit('No usable records fetched; existing index preserved. See source errors.')
    if prev['papers'] and prev.get('manifest',{}).get('pipeline_version')!=v02.VERSION: raise SystemExit('V0.1 index cannot be promoted: use separate --output and rebuild from sources.')
    merged=deduplicate(prev['papers']+rows)
    if len(merged)>cfg['max_public_papers']: raise SystemExit('Public corpus safety cap reached; use sharded output before expanding. Existing index preserved.')
    v02.classify(sys.modules[__name__],merged,domains,args.classifier,cfg); apply_reviews(merged,args.root/'pipeline/reviews.json',domains)
    versions=v02.version_candidates(sys.modules[__name__],merged)
    quality=v02.audit(sys.modules[__name__],merged,versions,report,len(prev['papers']),len(rows),audit_path)
    merged=[r for r in merged if r['relevance']['status']=='accepted_candidate']
    if not merged: raise SystemExit('No relevant candidates; audit files written; previous index preserved.')
    if args.github and not args.fixture: repos,gh_report=enrich_repos(merged,client,cfg,prev['repositories']); report.append(gh_report)
    else: repos=prev['repositories']
    index,graph=outputs(merged,domains,repos,report,args)
    index['manifest'].update(pipeline_version=v02.VERSION,collection_mode=args.mode,quality=quality,coverage='Capped, relevance-gated candidate corpus; not a census. Field/contribution labels are unreviewed unless marked reviewed. Historical windows use relevance-ranked OpenAlex samples and recent-first arXiv samples per year. OpenReview venue samples are not date filtered. Counts are not calibrated research trends.')
    accepted_ids={r['id'] for r in merged}
    index['version_candidates']=[v for v in versions if all(pid in accepted_ids for pid in v['papers'])]
    for v in index['version_candidates']:
        graph['edges'].append({'source':v['papers'][0],'target':v['papers'][1],'relation':'possible_version_of','status':'candidate','evidence':v['basis']})
    if len({r['id'] for r in index['papers']})!=len(index['papers']): raise SystemExit('Duplicate public IDs; output preserved')
    ids={n['id'] for n in graph['nodes']}; assert all(e['source'] in ids and e['target'] in ids for e in graph['edges'])
    dump(output/'graph.json',graph); dump(output/'index.json',index); dump(output/'manifest.json',index['manifest'])
    print(json.dumps(index['manifest'],ensure_ascii=False,indent=2))
if __name__=='__main__': main()
