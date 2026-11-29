"""Estimate gate precision/recall using a completed stratified audit sample. No auto-publication."""
import argparse,csv,json,collections,math
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('sample',type=Path);p.add_argument('quality',type=Path);args=p.parse_args()
q=json.loads(args.quality.read_text(encoding='utf-8'));population=q['relevance_counts'];rows=list(csv.DictReader(args.sample.open(encoding='utf-8-sig',newline='')))
if not rows or any(r['human_relevance'].strip().lower() not in {'yes','no'} for r in rows):raise SystemExit('Complete human_relevance (yes/no) for every sampled row first.')
if len({r['paper_id'] for r in rows})!=len(rows):raise SystemExit('Duplicate sample rows')
groups=collections.defaultdict(list)
for r in rows:groups[r['stratum']].append(r['human_relevance'].strip().lower()=='yes')
if set(groups)!=set(population) or any(len(g)!=min(40,population[k]) for k,g in groups.items()):raise SystemExit('Sample strata or counts differ from original audit')
estimated={k:population[k]*sum(g)/len(g) for k,g in groups.items()};tp=estimated.get('accepted_candidate',0);accepted=population.get('accepted_candidate',0);total=sum(estimated.values())
# Stratified finite-population variance approximation (sample variance, simple random sample within stratum).
var=0
for k,g in groups.items():
    n=len(g);N=population[k];prop=sum(g)/n
    if n>1:var+=N*N*(1-n/N)*prop*(1-prop)/(n-1)
    elif n<N:var=float('nan')
out={'sample_size':len(rows),'strata':{k:{'N':population[k],'n':len(g),'relevant_in_sample':sum(g)} for k,g in groups.items()},'estimated_relevant_in_candidate_pool':total,'gate_precision_estimate':tp/accepted if accepted else None,'gate_recall_estimate_within_candidate_pool':tp/total if total else None,'estimated_relevant_total_standard_error_approx':math.sqrt(var) if math.isfinite(var) else None,'limitations':'Estimates only for this retrieved candidate pool, not all AI literature. Human labels must be independently reviewed. No field or contribution accuracy estimated by this script.'}
print(json.dumps(out,indent=2))
