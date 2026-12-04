"""Exact-edition fallback adapters. Never use a title search as publication proof."""
import hashlib, re, time
from urllib.parse import urljoin,urlparse
from bs4 import BeautifulSoup

DBLP={'ICML':('icml','icml'),'AISTATS':('aistats','aistats'),'UAI':('uai','uai'),'COLT':('colt','colt'),'ICLR':('iclr','iclr'),'NeurIPS':('nips','neurips'),'CVPR':('cvpr','cvpr'),'ICCV':('iccv','iccv'),'ALT':('alt','alt'),'CoRL':('corl','corl')}

def label(a):
    return ' '.join(a.stripped_strings)

def paper_link_title(a):
    t=label(a)
    if t.lower() not in ('abs','abstract','html','paper','view paper',''):
        return t
    # PMLR and JMLR list the title separately from the link labeled "abs".
    parent=a.find_parent(class_='paper')
    if parent:
        title=parent.select_one('.title')
        if title:return label(title)
    dd=a.find_parent('dd')
    if dd:
        dt=dd.find_previous_sibling('dt')
        if dt:return label(dt)
    # Detail page must independently supply the real title; placeholder only for discovery.
    return ''

def discover(soup,index,pattern,research_title):
    host=urlparse(index).netloc;out={}
    for a in soup.find_all('a',href=True):
        u=urljoin(index,a['href']);p=urlparse(u)
        if p.scheme!='https' or p.netloc!=host or not re.fullmatch(pattern,p.path,re.I):continue
        if re.search(r'(?:^|/)(?:index|preface|frontmatter|contents|editorial)(?:[-_.]|$)',p.path,re.I):continue
        t=paper_link_title(a)
        if t and not research_title(t):continue
        out[u]=t or out.get(u,'')
    return out

def section_abstract(s):
    el=s.select_one('#abstract, .abstract, #abstract-text')
    if el:return label(el)
    for h in s.find_all(['h2','h3','h4']):
        if label(h).lower()=='abstract':
            el=h.find_next_sibling()
            if el:return label(el)
    return ''

def official_jmlr(vb,client,v,y,cap,rows,info):
    # Whole calendar year only: official JMLR volumes identify year, not exact date.
    vol=y-1999
    if vol<1:raise ValueError('JMLR predates requested year')
    pattern=rf'/papers/v{vol}/\d{{2,4}}-\d+[a-z]?\.html'
    failures=[];candidates={}
    for host in ('www.jmlr.org','jmlr.org'):
        index=f'https://{host}/papers/v{vol}/'
        try:
            s=vb.html(client,index);links=discover(s,index,pattern,vb.research_title)
            if not links:raise RuntimeError('No JMLR article links')
            candidates={u:(t,index) for u,t in links.items()};break
        except Exception as e:failures.append(str(e)[:180])
    if not candidates:raise RuntimeError('; '.join(failures))
    info['matches_reported']=len(candidates);info['sampling']='stable hash of official JMLR volume links';info['mirror_errors']=failures
    for u in sorted(candidates,key=lambda s:hashlib.sha256(s.encode()).hexdigest())[:cap*3]:
        if len(rows)>=cap:break
        title,index=candidates[u]
        try:
            s=vb.html(client,u);title=next(iter(vb.meta(s,'citation_title')),title)
            h=s.find('h2')
            if not title and h:title=label(h)
            authors=vb.meta(s,'citation_author')
            if not authors and h:
                el=h.find_next_sibling('p')
                if el:authors=[a.strip() for a in label(el).split(';')[0].split(',') if a.strip()]
            if not vb.research_title(title) or not authors:continue
            a=next(iter(vb.meta(s,'citation_abstract')), '') or section_abstract(s)
            r=vb.b.paper(title,a,authors,date=str(y),venue=v['id'],url=u,external_topics=[],sources=[vb.b.provenance('jmlr_official',u,u,index)])
            r['publication_proofs']=[vb.proof(v,u,y,'official JMLR published volume article',proceedings=index,date_precision='edition_year',volume=vol)]
            rows.append(r)
        except Exception as e:failures.append(str(e)[:180])
    info['detail_errors']=len(failures)

def dblp_parse(vb,soup,v,y,toc):
    """Only entries from an exact main conference edition TOC, not global search."""
    stream=DBLP[v['id']][0];out=[]
    for li in soup.select('li.entry.inproceedings'):
        k=li.get('data-key','')
        if not re.fullmatch(r'conf/'+re.escape(stream)+r'/[^/]+',k):continue
        c=li.select_one('.data') or li
        t=c.select_one('span.title');title=label(t) if t else ''
        if not vb.research_title(title):continue
        yr=c.select_one('[itemprop="datePublished"]')
        if yr and label(yr).strip()!=str(y):continue
        book=c.select_one('[itemprop="isPartOf"]')
        if book and re.search(r'workshop|findings|companion|demo|doctoral|tutorial|position paper',label(book),re.I):continue
        authors=[]
        for el in c.select('[itemprop="author"]'):
            n=el.select_one('[itemprop="name"]') or el
            if label(n):authors.append(label(n))
        if not authors:continue
        u='https://dblp.org/rec/'+k
        # DOI may appear in the electronic-edition navigation, but is not required for proof.
        ees=[a.get('href','') for a in li.select('a[href]')];d=next((vb.b.doi(e) for e in ees if urlparse(e).netloc=='doi.org' and not vb.b.doi(e).startswith('10.48550/arxiv.')),'')
        r=vb.b.paper(title,'',authors,doi=d,date=str(y),venue=v['id'],url=u,external_topics=[],sources=[vb.b.provenance('dblp',k,u,toc)])
        r['publication_proofs']=[vb.proof(v,u,y,'DBLP exact conference proceedings table of contents',proceedings=toc,date_precision='edition_year',dblp_key=k,track_precision='edition; track not independently verified')]
        out.append(r)
    return out

def dblp(vb,client,v,y,cap,rows,info):
    stream,prefix=DBLP[v['id']];errors=[]
    for host in ('dblp.org','dblp.uni-trier.de'):
        toc=f'https://{host}/db/conf/{stream}/{prefix}{y}.html'
        try:
            s=vb.html(client,toc);pool=dblp_parse(vb,s,v,y,toc)
            if not pool:raise RuntimeError('No eligible DBLP entries in exact edition')
            info.update(matches_reported=len(pool),sampling='stable hash of DBLP edition records',toc=toc,mirror_errors=errors)
            rows.extend(sorted(pool,key=lambda r:hashlib.sha256(r['url'].encode()).hexdigest())[:cap]);return
        except Exception as e:errors.append(str(e)[:180])
    raise RuntimeError('; '.join(errors))

def collect_one(vb,client,v,lo,hi,cap,mode):
    y=int(lo[:4]);full=lo==f'{y}-01-01' and hi==f'{y}-12-31';rows=[];attempts=[]
    if v['kind']=='conference' and (mode=='incremental' or not full):return rows,{'status':'skipped','not_configured':'conference requires full historical year','attempts':[]}
    if v['id']=='ICCV' and y%2==0:return rows,{'status':'skipped','not_configured':'no ICCV edition this year','attempts':[]}
    adapters=[]
    if v['kind']=='journal':
        adapters.append(('openalex_issn',lambda r,i:vb.journal(client,v,lo,hi,cap,r,i)))
        if v['id']=='JMLR' and full:adapters.append(('jmlr_official',lambda r,i:official_jmlr(vb,client,v,y,cap,r,i)))
    else:
        adapters.append((v['adapter'],lambda r,i:vb.conference(client,v,y,cap,r,i)))
        if v['id'] in DBLP:adapters.append(('dblp_exact_edition',lambda r,i:dblp(vb,client,v,y,cap,r,i)))
    for name,fn in adapters:
        batch=[];info={}
        try:
            fn(batch,info);state='ok' if len(batch)>=cap else ('partial' if batch else 'empty')
        except Exception as e:state='partial' if batch else 'error';info['error']=str(e)[:250]
        attempts.append(dict(adapter=name,status=state,received=len(batch),**info))
        # Prefer a complete single adapter instead of mixing two differently sampled lists.
        if len(batch)>len(rows):rows=batch
        if len(rows)>=cap:break
    status='ok' if len(rows)>=cap else ('partial' if rows else 'error')
    return rows,{'status':status,'attempts':attempts,'cap_reached':len(rows)>=cap,'fallback_used':len(attempts)>1}

def completeness(report):
    failures=[{'venue_id':r.get('venue_id'),'window':r.get('window'),'status':r['status'],'received':r.get('received',0),'cap':r.get('cap')} for r in report if r.get('venue_id') and r['status']!='skipped' and not r.get('cap_reached')]
    expected=sum(bool(r.get('venue_id')) and r['status']!='skipped' for r in report)
    return {'status':'pass' if expected and not failures else 'incomplete','expected_venue_windows':expected,'passed_venue_windows':expected-len(failures),'failures':failures,'note':'Smoke test requires requested sample cap for every applicable venue-window; not a census or accuracy guarantee.'}

def enrich_missing(vb,client,rows,limit=40):
    """Enrich missing abstracts from exact title + first author + near year; never alters publication proof."""
    import os
    key=os.getenv('OPENALEX_API_KEY','');headers={'Authorization':'Bearer '+key} if key else {}
    counts={'attempted':0,'matched':0,'errors':0,'ambiguous_or_no_match':0}
    for r in [p for p in rows if not p.get('abstract')][:limit]:
        counts['attempted']+=1
        try:
            w=client.get('https://api.openalex.org/works',{'search.title':r['title'],'per_page':5},headers).json()['results'];matches=[]
            for x in w:
                y=vb.b.year(x.get('publication_date'));ry=vb.b.year(r.get('date'));a=(x.get('authorships') or [{}])[0].get('author',{}).get('display_name','')
                if vb.b.norm(x.get('title') or x.get('display_name') or '')!=vb.b.norm(r['title']) or not a or not r.get('authors') or vb.b.norm(a)!=vb.b.norm(r['authors'][0]) or not y or not ry or abs(y-ry)>1 or x.get('is_retracted') is not False:continue
                if r.get('doi') and x.get('doi') and vb.b.doi(x['doi'])!=r['doi']:continue
                if x.get('abstract_inverted_index'):matches.append(x)
            if len(matches)!=1:counts['ambiguous_or_no_match']+=1;continue
            x=matches[0];r['abstract']=vb.b.abstract_from_index(x['abstract_inverted_index']);r['sources'].append(vb.b.provenance('openalex_abstract_enrichment',x['id'],x['id'],'exact title + first author + near year'));counts['matched']+=1
        except Exception:counts['errors']+=1
    return counts
