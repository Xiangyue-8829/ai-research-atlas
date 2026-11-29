"""V0.2 candidate ingestion; scores are heuristic, not calibrated probabilities."""
import collections, datetime as dt, hashlib, random, re, csv, json, sys
from pathlib import Path
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
import numpy as np

VERSION='atlas-v0.2.0'
# Deliberately excludes generic terms such as learning, prediction, reasoning, model.
ANCHOR=re.compile(r'\b(?:machine learning|artificial intelligence|deep learning|neural networks?|transformers?|language models?|foundation models?|reinforcement learning|computer vision|robot(?:ics|ic|s)?|bayesian (?:inference|learning|optimization|networks?|models?|nonparametrics)|posterior (?:approximation|inference|sampling)|causal (?:inference|discovery|identification|effect estimation)|variational inference|gaussian processes?|markov chain monte carlo|statistical learning|generalization bounds?|probabilistic (?:inference|graphical models?|programming)|graph neural|diffusion models?|generative models?|self.supervised|contrastive learning|federated learning|differential privacy|speech recognition|natural language processing|information retrieval|recommender systems?|multi.agent|ai agents?|world models?|neuro.symbolic|physics.informed neural|scientific machine learning|model predictive control|state space models?|time series forecasting|computational neuroscience|automated theorem proving|in.context learning|large language models?|llms?|retrieval.augmented generation|support vector machines?|random forests?|gradient boosting|xgboost|semantic segmentation|object detection|image classification|speech synthesis|multimodal learning|uncertainty quantification|stochastic gradient|empirical risk minimization|pac.bayes|online learning theory|conformal prediction|optimal transport|score.based generative)\b',re.I)
CORE_ARXIV={'cs.AI','cs.LG','stat.ML','cs.CL','cs.CV','cs.RO','cs.NE'}
# Contribution signals are sentence-local, requiring a claim cue and a target.
CUE=re.compile(r'\b(?:we (?:propose|introduce|present|develop|design|construct|release|derive|prove|establish|show|demonstrate|study|investigate|evaluate|analy[sz]e|provide|conduct|perform|collect|curate|apply|adapt|build|implement|characteri[sz]e|examine|compare)|(?:this|our) (?:paper|work|study|research|method|approach|framework|analysis|survey|review) (?:proposes|introduces|presents|develops|provides|investigates|examines|establishes|demonstrates|analy[sz]es|offers)|(?:we )?(?:contribute|report|find|theoretically prove)|(?:is|are) (?:proposed|introduced|presented|developed))\b',re.I)
TARGETS={
 'theory':r'\b(?:theorem|proof|theoretical (?:guarantees?|analysis|results?)|convergence (?:rate|guarantee|bound)|generalization bound|sample complexity|regret bound|identifiability)\b',
 'model':r'\b(?:architecture|neural network|generative model|probabilistic model|world model|model architecture|transformer model)\b',
 'algorithm':r'\b(?:algorithm|estimator|inference (?:method|procedure|scheme)|optimization (?:method|scheme)|novel method|new method|new approach|novel approach|efficient method)\b',
 'paradigm':r'\b(?:learning paradigm|training paradigm|training (?:strategy|scheme|objective)|learning objective|self.supervised framework|learning protocol)\b',
 'dataset':r'\b(?:dataset|data set|corpus|annotated collection)\b',
 'benchmark':r'\b(?:benchmark|benchmarking suite|test suite|evaluation suite)\b',
 'evaluation':r'\b(?:evaluation (?:metric|protocol|framework|methodology)|scoring (?:method|rubric|scheme)|assessment (?:metric|protocol)|performance measure)\b',
 'empirical':r'\b(?:empirical (?:study|analysis|investigation|results)|controlled experiment|systematic comparison|ablation study|scaling laws?)\b',
 'analysis':r'\b(?:interpretability|mechanistic analysis|internal mechanisms?|learned representations?|feature attribution|internal representations?)\b',
 'system':r'\b(?:software framework|toolkit|software library|platform|distributed system|inference engine|runtime|system architecture)\b',
 'applied':r'\b(?:clinical|medical|industrial|real.world|scientific discovery|financial|biological|agricultural|healthcare|robotic application)\b',
 'survey':r'\b(?:survey|taxonomy|systematic review|scoping review|literature review|meta.analysis)\b'}
TARGETS={k:re.compile(v,re.I) for k,v in TARGETS.items()}
NOVEL_DATA=re.compile(r'\b(?:releas\w*|collect\w*|curat\w*|construct\w*|introduc\w*|present\w*|creat\w*|build\w*|new|novel)\b.{0,100}\b(?:datasets?|data sets?|corpus|annotated collection|benchmarks?|benchmarking suite|test suite|evaluation suite)\b',re.I)
NOT_OURS=re.compile(r'\b(?:existing|publicly available|standard|previously published|prior)\s+(?:datasets?|benchmarks?|corpus|test suites?)\b',re.I)
SIGNALS={
 'research_problem':re.compile(r'\b(?:we address|we tackle|we study|this work addresses|problem of|challenge of|our goal|our objective)\b',re.I),
 'research_gap':re.compile(r'\b(?:existing methods|prior work|current approaches|remains? (?:an? )?(?:open|unresolved|challenging)|lack of|fails? to)\b',re.I),
 'proposed_method':re.compile(r'\b(?:we propose|we introduce|we develop|our approach|our method)\b',re.I),
 'mathematical_foundation':re.compile(r'\b(?:based on|building on|derived from|formulated as|theoretical framework|mathematical formulation)\b',re.I),
 'key_findings':re.compile(r'\b(?:results (?:show|demonstrate|indicate|suggest)|we find|we demonstrate|our findings|experiments show)\b',re.I),
 'assumptions':re.compile(r'\b(?:we assume|under the assumption|assuming that|under mild conditions|requires that)\b',re.I),
 'limitations':re.compile(r'\b(?:our (?:main )?limitations?|limitation of our|our method (?:cannot|fails)|we do not address)\b',re.I),
 'future_work':re.compile(r'\b(?:future work|future research|we leave .{0,80} for future|remains? an open problem)\b',re.I)}

def windows(since,until,mode):
    a,b=map(dt.date.fromisoformat,(since,until))
    if mode!='historical': return [(since,until)]
    return [(max(a,dt.date(y,1,1)).isoformat(),min(b,dt.date(y,12,31)).isoformat()) for y in range(a.year,b.year+1)]

def collect(b,args,cfg,domains):
    client=b.Client(); out=[]; report=[]
    def run(source,query,lo,hi,cap,fn,field=None):
        rows=[]; info={}
        try:
            fn(rows,info)
            status='ok'
        except Exception as e:
            status='partial' if rows else 'error'; info['error']=str(e)[:200]
            print(f'WARNING {source}: {str(e)[:200]}',file=sys.stderr)
        out.extend(rows)
        report.append(dict(source=source,query=query,field=field,window={'from':lo,'to':hi},status=status,received=len(rows),cap=cap,cap_reached=len(rows)>=cap,**info))
    for lo,hi in windows(args.since,args.until,args.mode):
        if 'openalex' in args.sources:
            import os
            key=os.getenv('OPENALEX_API_KEY',''); headers={'Authorization':'Bearer '+key} if key else {}
            for d in domains:
                phrases=cfg['phrases'][d['id']]; q=' OR '.join('"'+p+'"' for p in phrases)
                def fetch(rows,info,q=q):
                    cursor='*'; seen=set(); remaining=args.per_field
                    while remaining>0 and cursor:
                        if cursor in seen: raise RuntimeError('Repeated cursor')
                        seen.add(cursor)
                        if rows and not key: info['pagination_limited_without_key']=True;break
                        p={'search.title_and_abstract':q,'filter':f'from_publication_date:{lo},to_publication_date:{hi},type:article|preprint|review','per_page':min(100,remaining),'cursor':cursor}
                        # Default relevance ranking avoids harvesting only newest unrelated papers.
                        data=client.get('https://api.openalex.org/works',p,headers).json(); meta=data.get('meta') or {}; info.setdefault('matches_reported',meta.get('count')); batch=data['results']; rows.extend(b.openalex_record(w,q) for w in batch);remaining-=len(batch);cursor=meta.get('next_cursor') if batch else None
                run('openalex',q,lo,hi,args.per_field,fetch,d['id'])
        if 'arxiv' in args.sources:
            cats=' OR '.join('cat:'+c for c in cfg['arxiv_categories']);q=f'({cats}) AND submittedDate:[{lo.replace("-","")}0000 TO {hi.replace("-","")}2359]'
            def fetch(rows,info):
                for start in range(0,args.arxiv_limit,100):
                    n=min(100,args.arxiv_limit-start); batch=b.arxiv_records(client.get('https://export.arxiv.org/api/query',{'search_query':q,'start':start,'max_results':n,'sortBy':'submittedDate','sortOrder':'descending'},arxiv=True).content,q);rows.extend(batch)
                    if len(batch)<n:break
            run('arxiv',q,lo,hi,args.arxiv_limit,fetch)
    if 'openreview' in args.sources:
        for venue in cfg['openreview_venues']:
            def fetch(rows,info):
                for off in range(0,args.openreview_limit,100):
                    n=min(100,args.openreview_limit-off); batch=client.get('https://api2.openreview.net/notes',{'content.venueid':venue,'limit':n,'offset':off}).json()['notes'];rows.extend(b.openreview_record(x,venue) for x in batch)
                    if len(batch)<n:break
            run('openreview',venue,None,None,args.openreview_limit,fetch)
    return out,report,client

def evidence(text,start,end):
    # No abstract text or excerpts in public artifacts. Hash/offset refer to normalized abstract at ingestion.
    return {'start':start,'end':end,'abstract_sha256':hashlib.sha256(text.encode()).hexdigest(),'segment_sha256':hashlib.sha256(text[start:end].encode()).hexdigest(),'basis':'normalized abstract sentence; retrieve original source for review'}

def sentences(a):
    for m in re.finditer(r'[^\n]+?(?:[.!?](?=\s+[A-Z]|\s*$)|$)',a):
        s=m.group();
        if s.strip(): yield s,m.start(),m.end()

def extract(a):
    found={};signals={}
    for s,start,end in sentences(a):
        ev=evidence(a,start,end)
        for k,pat in SIGNALS.items():
            if k not in signals and pat.search(s):signals[k]={'status':'candidate','evidence':ev}
        if not CUE.search(s):continue
        for k,pat in TARGETS.items():
            if k in found or not pat.search(s):continue
            if k in ('dataset','benchmark') and (not NOVEL_DATA.search(s) or NOT_OURS.search(s)):continue
            if k=='applied' and not re.search(r'\b(?:apply|adapt|deploy|evaluate|demonstrate|implement)',s,re.I):continue
            found[k]={'id':k,'status':'candidate','basis':'abstract claim + contribution cue','evidence':ev}
    return list(found.values()),signals

def classify(b,rows,domains,mode,cfg):
    fresh=[r for r in rows if 'abstract' in r or r.get('classification',{}).get('version')!=VERSION]
    if not fresh:return
    # Short per-domain profiles plus individual topic phrases avoid truncating a concatenated taxonomy.
    profiles=[]; mapping=[]
    for i,d in enumerate(domains):
        for p in [d['en']+'; '+ '; '.join(cfg['phrases'][d['id']]),*d.get('topics',[])]:
            profiles.append(str(p));mapping.append(i)
    texts=[r.get('title','')+' '+r.get('title','')+' '+r.get('abstract','') for r in fresh]
    vec=TfidfVectorizer(stop_words='english',ngram_range=(1,2),sublinear_tf=True,max_features=80000);m=vec.fit_transform(profiles+texts)
    def aggregate(s):return np.stack([s[:,np.array(mapping)==i].max(axis=1) for i in range(len(domains))],axis=1)
    lexical=aggregate(cosine_similarity(m[len(profiles):],m[:len(profiles)]));scores=lexical
    if mode=='hybrid':
        from sentence_transformers import SentenceTransformer
        model=SentenceTransformer('sentence-transformers/all-MiniLM-L6-v2')
        a=model.encode(profiles,normalize_embeddings=True,show_progress_bar=False);parts=[(r.get('title',''),r.get('title','')+'. '+r.get('abstract','')) for r in fresh]
        t=model.encode([x for p in parts for x in p],normalize_embeddings=True,show_progress_bar=False); semantic=aggregate((.4*(t[::2]@a.T)+.6*(t[1::2]@a.T)).clip(0,1));scores=.35*lexical+.65*semantic
    for i,r in enumerate(fresh):
        title=r.get('title','');a=r.get('abstract',''); topic=r.get('external_topics',[]); source_core=bool(set(topic)&CORE_ARXIV);title_hit=bool(ANCHOR.search(title));abs_hit=bool(ANCHOR.search(a));topic_hit=any(ANCHOR.search(str(t)) for t in topic)
        ranked=np.argsort(-scores[i]);top=float(scores[i,ranked[0]]);threshold=.07 if mode=='lexical' else .24
        tags=[{'id':domains[j]['id'],'score':round(float(scores[i,j]),4),'status':'candidate'} for j in ranked[:3] if scores[i,j]>=threshold and scores[i,j]>=.7*top]
        # Relevance gate is independent from taxonomy assignment. Weak signals are review-only.
        accept=bool(tags) and (title_hit or (abs_hit and (source_core or topic_hit)) or (source_core and bool(a)))
        status='accepted_candidate' if accept else ('review' if title_hit or abs_hit or topic_hit or source_core or tags else 'rejected_candidate')
        r['relevance']={'status':status,'signals':{'title_anchor':title_hit,'abstract_anchor':abs_hit,'topic_anchor':topic_hit,'core_arxiv_category':source_core},'top_field_score':round(top,4),'rule':VERSION}
        r['fields']=tags;r['contributions'],r['research_signals']=extract(a);r['open_problem_candidate']=bool(b.GAP.search(a) or 'limitations' in r['research_signals'] or 'future_work' in r['research_signals'])
        r['classification']={'version':VERSION,'method':mode,'abstract_available':bool(a),'review_status':'unreviewed','score_kind':'heuristic similarity, not probability'}
        r['repositories']=b.unique((r.get('repositories') or [])+['https://github.com/'+owner+'/'+repo.removesuffix('.git').rstrip('.') for owner,repo in b.REPO.findall(a+' '+r.get('code_text','')) if owner not in ('topics','orgs','search') and repo not in ('repositories','issues')])
        for review,key in [('field_review','fields'),('contribution_review','contributions')]:
            if review in r:r[key]=r[review]

def version_candidates(b,rows):
    # Conflicting persistent IDs are NEVER merged automatically. Exact title, full ordered authors, near-year -> candidate group.
    groups=collections.defaultdict(list)
    for r in rows:
        t=b.norm(r.get('title','')); au=tuple(b.norm(a) for a in r.get('authors',[]))
        if len(t)>25 and au and all(au):groups[t,au].append(r)
    out=[]
    for g in groups.values():
        if len(g)<2:continue
        for i,r in enumerate(g):
            for s in g[i+1:]:
                y,z=b.year(r.get('date')),b.year(s.get('date'))
                if y and z and abs(y-z)<=2:out.append({'papers':[r['id'],s['id']],'status':'candidate','basis':'same normalized title and ordered authors; near publication year; no automatic merge'})
    return out

def audit(b,rows,versions,report,previous_count,raw_count,path):
    path.mkdir(parents=True,exist_ok=True); counts=collections.Counter(r['relevance']['status'] for r in rows); strata=collections.defaultdict(list)
    for r in rows:strata[r['relevance']['status']].append(r)
    rng=random.Random(42);sample=[]
    for status,g in sorted(strata.items()):
        for r in rng.sample(sorted(g,key=lambda x:x['id']),min(40,len(g))):
            sample.append({'paper_id':r['id'],'title':r['title'],'url':r.get('url',''),'stratum':status,'candidate_fields':';'.join(x['id'] for x in r['fields']),'candidate_contributions':';'.join(x['id'] for x in r['contributions']),'human_relevance':'','human_fields':'','human_contributions':'','review_notes':''})
    with (path/'review-sample.csv').open('w',encoding='utf-8-sig',newline='') as f:
        keys=['paper_id','title','url','stratum','candidate_fields','candidate_contributions','human_relevance','human_fields','human_contributions','review_notes'];w=csv.DictWriter(f,fieldnames=keys);w.writeheader();w.writerows({k:("'"+str(val) if str(val).lstrip().startswith(('=','+','-','@','\t','\r')) else val) for k,val in row.items()} for row in sample)
    b.dump(path/'quarantine.json',[{'id':r['id'],'title':r['title'],'url':r.get('url'),'fields':r['fields'],'relevance':r['relevance'],'sources':r.get('sources',[])} for r in rows if r['relevance']['status']!='accepted_candidate'])
    b.dump(path/'version-candidates.json',versions)
    quality={'version':VERSION,'raw_received':raw_count,'previous_papers':previous_count,'unique_candidates':len(rows),'relevance_counts':dict(counts),'source_errors':sum(x['status'] in ('error','partial') for x in report),'capped_queries':sum(bool(x.get('cap_reached')) for x in report),'version_candidate_pairs':len(versions),'sample_size':len(sample),'human_accuracy':None,'note':'Candidate gate and sample are not a measured accuracy estimate. Review all strata before publishing.'}
    b.dump(path/'quality.json',quality);return quality
