#!/usr/bin/env python3
"""Strict venue-first staged corpus; no automatic publication. V0.2 remains reproducible."""
import argparse, collections, datetime as dt, hashlib, os, re, sys, time
from pathlib import Path
from urllib.parse import urljoin,urlparse
from bs4 import BeautifulSoup
import build as b
import v02
VERSION='atlas-v0.3.0'
NONRESEARCH=re.compile(r'^(?:editorial\b|errat(?:um|a)\b|corrigendum\b|correction\b|retraction\b|front matter\b|preface\b|table of contents\b|author index\b|welcome message\b|proceedings of\b|list of reviewers\b|call for papers\b)',re.I)

def research_title(s): return bool(s and len(s.strip())>5 and not NONRESEARCH.search(s.strip()))
def proof(v,url,year,basis,**kw):
    return {'venue_id':v['id'],'venue_name':v['name'],'venue_kind':v['kind'],'edition_year':year,'status':'venue_verified','basis':basis,'url':url,'registry_version':'atlas-venue-registry-1',**kw}
def validate_journal(w,v,lo,hi):
    loc=w.get('primary_location') or {}; s=loc.get('source') or {}; issns=set(s.get('issn') or [])|{s.get('issn_l')}; allowed=set(v['issns']); date=w.get('publication_date') or ''
    if not (s.get('type')=='journal' and issns&allowed and loc.get('version')=='publishedVersion' and w.get('type') in ('article','review') and w.get('is_retracted') is False and w.get('is_paratext') is False and lo<=date<=hi and research_title(w.get('title') or w.get('display_name'))):return None
    # ISSN is the authoritative identifier; require the expected normalized title too.
    canonical=lambda x: re.sub(r'^the ', '', b.norm(x or ''))
    if canonical(s.get('display_name'))!=canonical(v['name']):return None
    # A preprint DOI is never sufficient evidence of journal publication.
    if b.doi(w.get('doi')).startswith('10.48550/arxiv.'):return None
    r=b.openalex_record(w,v['id']);
    if not any(r.get('authors',[])):return None
    r['publication_proofs']=[proof(v,w['id'],b.year(date),'OpenAlex primary published journal location + ISSN',source_id=s.get('id'),matched_issns=sorted(issns&allowed),work_type=w['type'],date_precision='day')];return r

def journal(client,v,lo,hi,cap,rows,info):
    key=os.getenv('OPENALEX_API_KEY','');headers={'Authorization':'Bearer '+key} if key else {};cursor='*';seen=set();scanned=0;rejected=0
    # Cap scanned records separately; no claim of a complete census when capped.
    scan_limit=max(cap*5,100)
    while cursor and len(rows)<cap and scanned<scan_limit:
        if cursor in seen:raise RuntimeError('Repeated OpenAlex cursor')
        seen.add(cursor)
        p={'filter':f'primary_location.source.issn:{"|".join(v["issns"])},from_publication_date:{lo},to_publication_date:{hi},type:article|review,is_retracted:false,is_paratext:false','per_page':min(100,scan_limit-scanned),'cursor':cursor,'sort':'publication_date:asc'}
        data=client.get('https://api.openalex.org/works',p,headers).json();meta=data.get('meta') or {};info.setdefault('matches_reported',meta.get('count'));batch=data['results'];
        for w in batch:
            scanned+=1;r=validate_journal(w,v,lo,hi)
            if r:rows.append(r)
            else:rejected+=1
            if len(rows)>=cap:break
        cursor=meta.get('next_cursor') if batch else None
    info.update(scanned=scanned,publication_rejected=rejected,sampling='ascending publication date, capped',scan_cap_reached=scanned>=scan_limit)

def html(client,url):
    time.sleep(.15)
    return BeautifulSoup(client.get(url).text,'html.parser')
def conf_lists(v,y):
    a=v['adapter'];id=v['id'];year=str(y)
    if a=='pmlr':
        vol=v.get('volumes',{}).get(year)
        return [(f'https://proceedings.mlr.press/v{vol}/',rf'/v{vol}/[^/]+\.html')] if vol else []
    if a=='neurips':return [(f'https://proceedings.neurips.cc/paper_files/paper/{y}'+('/vol38-main-conference' if y==2025 else ''),rf'/paper_files/paper/{y}/hash/[^/]+-Abstract[^/]*\.html')] if y in (2024,2025) else []
    if a=='cvf':return [] if id=='ICCV' and y%2==0 else [(f'https://openaccess.thecvf.com/{id}{y}?day=all',rf'/content/{id}{y}/html/[^/]+_paper\.html')]
    if a=='acl':
        vols=[f'{y}.acl-long',f'{y}.acl-short'] if id=='ACL' else [f'{y}.emnlp-main']
        return [(f'https://aclanthology.org/volumes/{vol}/',rf'/{re.escape(vol)}\.[1-9]\d*/?') for vol in vols]
    return []
def links_for(soup,index,pattern):
    host=urlparse(index).netloc;out={}
    for a in soup.find_all('a',href=True):
        url=urljoin(index,a['href']);p=urlparse(url); title=b.clean(a.get_text(' ',strip=True))
        if p.scheme=='https' and p.netloc==host and re.fullmatch(pattern,p.path,re.I) and research_title(title):out[url]=title
    return out
def meta(soup,name): return [b.clean(m.get('content')) for m in soup.find_all('meta',attrs={'name':name}) if m.get('content')]
def conf_detail(client,v,y,url,title,index):
    s=html(client,url);ts=meta(s,'citation_title');title=ts[0] if ts else title
    if not research_title(title):return None
    authors=meta(s,'citation_author');abstract=meta(s,'citation_abstract')
    if not abstract:
        el=s.select_one('#abstract, .abstract, #abstract-text')
        if el:abstract=[b.clean(el.get_text(' ',strip=True))]
    if not authors:
        el=s.select_one('.authors, #authors')
        if el:authors=[x.strip() for x in el.get_text(' ',strip=True).split(',') if x.strip()]
    if not authors and v['adapter']=='neurips':
        for h in s.find_all(['h2','h3','h4']):
            if h.get_text(strip=True).lower()=='authors':
                el=h.find_next_sibling();authors=[x.strip() for x in el.get_text(' ',strip=True).split(',') if x.strip()] if el else [];break
    if not authors and v['adapter']=='neurips':
        h=s.find('h1');el=h.find_next_sibling('p') if h else None
        if el:authors=[x.strip() for x in el.get_text(' ',strip=True).split(',') if x.strip()]
    if not abstract and v['adapter']=='neurips':
        for h in s.find_all(['h2','h3','h4']):
            if h.get_text(strip=True).lower()=='abstract':
                el=h.find_next_sibling();abstract=[b.clean(el.get_text(' ',strip=True))] if el else [];break
    ds=meta(s,'citation_doi');d=b.doi(ds[0]) if ds else ''
    if v['adapter']=='neurips' and not d:
        for h in s.find_all(['h2','h3','h4']):
            if h.get_text(strip=True).lower()=='doi':
                el=h.find_next_sibling();a=el.find('a',href=True) if el else None
                if a and urlparse(a['href']).netloc=='doi.org':d=b.doi(a['href'])
                break
    if v['adapter']=='acl' and not d:
        # DOI not inferred: ACL ID is the stable official identifier.
        d=''
    if not authors:return None
    r=b.paper(title,abstract[0] if abstract else '',authors,doi=d,date=str(y),venue=v['id'],url=url,external_topics=[],sources=[b.provenance(v['adapter'],url,url,index)])
    r['publication_proofs']=[proof(v,url,y,'official main proceedings paper page',proceedings=index,date_precision='edition_year')];return r

def conference(client,v,y,cap,rows,info):
    if v['adapter']=='openreview':
        if y<2024:info['not_configured']='API v2 adapter only configured for 2024 onward';return
        venueid=f'ICLR.cc/{y}/Conference';offset=0;scanned=0;total=None
        while len(rows)<cap and scanned<cap*5:
            n=min(100,max(1,cap-len(rows)));data=client.get('https://api2.openreview.net/notes',{'content.venueid':venueid,'limit':n,'offset':offset}).json();batch=data['notes'];total=data.get('count',total)
            for note in batch:
                scanned+=1;c=note.get('content') or {};get=lambda k: c.get(k,{}).get('value') if isinstance(c.get(k),dict) else c.get(k)
                if get('venueid')!=venueid or not research_title(get('title')) or not get('authors'):continue
                label=str(get('venue') or '').lower()
                if any(x in label for x in ('withdraw','reject','submission','desk reject')):continue
                r=b.openreview_record(note,venueid);r['date']=str(y);r['venue']=v['id'];r['publication_proofs']=[proof(v,r['url'],y,'official OpenReview accepted venueid',venueid=venueid,date_precision='edition_year')];rows.append(r)
                if len(rows)>=cap:break
            offset+=len(batch)
            if len(batch)<n:break
        info.update(matches_reported=total,scanned=scanned,sampling='OpenReview offset order, capped');return
    lists=conf_lists(v,y)
    if not lists:info['not_configured']='No verified edition mapping or no edition in this year';return
    candidates={}
    for index,pattern in lists:
        s=html(client,index);ls=links_for(s,index,pattern)
        if not ls:raise RuntimeError('No matching main-proceedings links: '+index)
        for url,title in ls.items():candidates[url]=(title,index)
    info['matches_reported']=len(candidates);info['sampling']='stable SHA-256 ordering of official paper URLs, capped';errors=0;scanned=0
    for url in sorted(candidates,key=lambda u:hashlib.sha256(u.encode()).hexdigest())[:min(len(candidates),cap*2)]:
        if len(rows)>=cap:break
        scanned+=1;title,index=candidates[url]
        try:
            r=conf_detail(client,v,y,url,title,index)
            if r:rows.append(r)
            else:errors+=1
        except Exception as e:errors+=1;print(f'WARNING paper {url}: {str(e)[:150]}',file=sys.stderr)
    info.update(scanned=scanned,detail_errors=errors)
    if errors:info['partial']=True

def collect(args,reg):
    out=[];report=[];client=b.Client();active=[v for v in reg['venues'] if v['enabled'] and (not args.venues or v['id'] in args.venues)]
    if not active:raise ValueError('No enabled venues selected')
    for lo,hi in v02.windows(args.since,args.until,args.mode):
        y=int(lo[:4])
        for v in active:
            rows=[];info={};status='ok'
            try:
                if v['kind']=='journal':journal(client,v,lo,hi,args.per_venue,rows,info)
                elif args.mode=='incremental' or lo!=f'{y}-01-01' or hi!=f'{y}-12-31':info['not_configured']='Conference collection requires full edition-year window (historical)'
                else:conference(client,v,y,args.per_venue,rows,info)
                if info.get('not_configured'):status='skipped'
                elif info.get('partial'):status='partial'
                elif not rows:status='empty'
            except Exception as e:status='partial' if rows else 'error';info['error']=str(e)[:250];print(f'WARNING {v["id"]} {y}: {str(e)[:200]}',file=sys.stderr)
            out.extend(rows);report.append(dict(source=v['adapter'],venue_id=v['id'],query=v['name'],window={'from':lo,'to':hi},status=status,received=len(rows),cap=args.per_venue,cap_reached=len(rows)>=args.per_venue,**info))
            print(f'{v["id"]} {y}: {status}, {len(rows)} records',flush=True)
    return out,report,client

def merge(rows):
    # b.deduplicate doesn't preserve V0.3 proof; attach by matching stable exact identifiers
    # and official URL, never by title alone; avoid transferring unverified provenance.
    bykey=collections.defaultdict(list)
    def keys(r):return [(k,r[k]) for k in ('doi','arxiv_id','openalex_id','openreview_id','id','url') if r.get(k)]+[('source',s.get('id')) for s in r.get('sources',[]) if s.get('id')]
    for r in rows:
        if not any(r.get(k) for k in ('doi','arxiv_id','openalex_id','openreview_id','id')) and r.get('url'):
            r['id']='p-'+hashlib.sha256(r['url'].encode()).hexdigest()[:20]
        for k in keys(r):bykey[k].append(r)
    result=b.deduplicate(rows)
    for r in result:
        proofs={}
        for k in keys(r):
            for old in bykey[k]:
                for p in old.get('publication_proofs',[]):proofs[(p['venue_id'],p['url'])]=p
        r['publication_proofs']=list(proofs.values())
        if proofs:r['venue']=' / '.join(sorted({p['venue_id'] for p in proofs.values()}))
    return result

def gate(rows,reg):
    allowed={x['id']:x for x in reg['venues'] if x['enabled']}
    for r in rows:
        valid=[p for p in r.get('publication_proofs',[]) if p.get('status')=='venue_verified' and p.get('venue_id') in allowed and p.get('registry_version')==reg['version']]
        r['publication_proofs']=valid
        if not valid:r['relevance']['status']='rejected_candidate';r['relevance']['venue_gate']='missing verified venue proof';continue
        # Dedicated AI venues are the sampling frame. Weak field labels remain unreviewed;
        # cross-disciplinary outlets still need independent AI relevance signals.
        if any(allowed[p['venue_id']]['scope']=='dedicated' for p in valid):
            r['relevance']['status']='accepted_candidate';r['relevance']['venue_gate']='dedicated AI venue; topic label may be unassigned'
        else:r['relevance']['venue_gate']='cross-disciplinary relevance filter retained'

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--mode',choices=['historical','incremental'],default='historical');ap.add_argument('--since');ap.add_argument('--until');ap.add_argument('--per-venue',type=int,default=10);ap.add_argument('--venues',default='');ap.add_argument('--classifier',choices=['hybrid','lexical'],default='hybrid');ap.add_argument('--github',action='store_true');ap.add_argument('--root',type=Path,default=b.ROOT);ap.add_argument('--output',type=Path,required=True);ap.add_argument('--audit-dir',type=Path,required=True);ap.add_argument('--previous',type=Path);ap.add_argument('--fixture',type=Path);args=ap.parse_args()
    args.venues=[x.strip() for x in args.venues.split(',') if x.strip()];args.until=args.until or b.NOW.date().isoformat();args.since=args.since or ((b.NOW-dt.timedelta(days=7)).date().isoformat() if args.mode=='incremental' else None)
    if not args.since:ap.error('historical requires --since')
    if not 1<=args.per_venue<=200 or dt.date.fromisoformat(args.since)>dt.date.fromisoformat(args.until) or len(v02.windows(args.since,args.until,args.mode))>3:ap.error('invalid date range or cap (1–200, max 3 historical years)')
    if args.output.resolve()==(args.root/'data/research').resolve():ap.error('staging only; never write directly to public data')
    reg=b.load(Path(__file__).with_name('venues.json'));cfg=b.load(Path(__file__).with_name('config.json'));domains=b.load(args.root/'ai_research_atlas_data_2026.json')['domains'];allowed={v['id'] for v in reg['venues'] if v['enabled']}
    if set(args.venues)-allowed:ap.error('Unknown/disabled venues: '+','.join(sorted(set(args.venues)-allowed)))
    if args.fixture and args.previous:ap.error('fixtures cannot reuse live corpus')
    prev={'papers':[],'repositories':[]}
    if args.previous and args.previous.exists():
        prev=b.load(args.previous);m=prev.get('manifest',{})
        if m.get('pipeline_version')!=VERSION or m.get('mode')!='live-api' or m.get('venue_registry_version')!=reg['version']:raise SystemExit('Refusing previous non-V0.3/registry-mismatched corpus')
    if args.fixture:rows=b.load(args.fixture);report=[{'source':'synthetic','status':'test','received':len(rows)}];client=None
    else:rows,report,client=collect(args,reg)
    b.dump(args.audit_dir/'source-report.json',report);b.dump(args.audit_dir/'venue-registry.json',reg)
    rows=[r for r in rows if r.get('title') and r.get('sources') and r.get('publication_proofs')]
    if not rows:raise SystemExit('No verified new records; inspect source-report.json. Prior public corpus unchanged.')
    merged=merge(prev['papers']+rows)
    if len(merged)>cfg['max_public_papers']:raise SystemExit('Public corpus cap reached; sharding required.')
    v02.classify(b,merged,domains,args.classifier,cfg);b.apply_reviews(merged,args.root/'pipeline/reviews.json',domains);gate(merged,reg);versions=v02.version_candidates(b,merged);quality=v02.audit(b,merged,versions,report,len(prev['papers']),len(rows),args.audit_dir)
    accepted=[r for r in merged if r['relevance']['status']=='accepted_candidate']
    if not accepted:raise SystemExit('No relevant verified candidates; see audit.')
    if args.github and not args.fixture:repos,gh=b.enrich_repos(accepted,client,cfg,prev['repositories']);report.append(gh)
    else:repos=prev['repositories']
    index,graph=b.outputs(accepted,domains,repos,report,args);ids={n['id'] for n in graph['nodes']};venue_counts=collections.Counter();venue_years=collections.Counter();vv={v['id']:v for v in reg['venues']}
    for r in index['papers']:
        for vid in {p['venue_id'] for p in r['publication_proofs']}:
            venue_counts[vid]+=1;venue_years[(vid,r['year'])]+=1;nid='venue:'+vid
            if nid not in ids:graph['nodes'].append({'id':nid,'type':'publication_venue','label':vv[vid]['name']});ids.add(nid)
            graph['edges'].append({'source':r['id'],'target':nid,'relation':'published_at','status':'venue_verified','evidence':[p for p in r['publication_proofs'] if p['venue_id']==vid]})
    index['venues']=[{'id':v['id'],'name':v['name'],'kind':v['kind'],'enabled':v['enabled'],'count':venue_counts[v['id']]} for v in reg['venues']];index['venue_years']=[{'venue':v,'year':y,'count':n} for (v,y),n in sorted(venue_years.items())];pids={r['id'] for r in index['papers']};index['version_candidates']=[v for v in versions if all(pid in pids for pid in v['papers'])]
    for v in index['version_candidates']:graph['edges'].append({'source':v['papers'][0],'target':v['papers'][1],'relation':'possible_version_of','status':'candidate','evidence':v['basis']})
    index['manifest'].update(pipeline_version=VERSION,venue_registry_version=reg['version'],collection_mode=args.mode,quality=quality,n_venues=len(venue_counts),coverage='Editorial venue allowlist; verified publication-source candidates, capped samples, not a census or ranking. Conference year is edition year, journal year publication year. Automated research labels are unreviewed. Journal metadata does not independently prove peer review.')
    assert len(pids)==len(index['papers']) and all(e['source'] in ids and e['target'] in ids for e in graph['edges']) and all(r['publication_proofs'] for r in index['papers'])
    for name,obj in [('index.json',index),('graph.json',graph),('manifest.json',index['manifest'])]:b.dump(args.output/name,obj)
    print(f'Verified candidates: {len(accepted)}; venues: {len(venue_counts)}; nodes: {len(graph["nodes"])}; edges: {len(graph["edges"])}')
if __name__=='__main__':main()
