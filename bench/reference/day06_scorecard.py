"""Offline, standard-library scorer for the six-day plan. No network traffic."""
from pathlib import Path
import csv,json,random,math,statistics,sys
from collections import defaultdict
from schedule import frames,verify
root=Path(__file__).parent
fields='pair_id policy outcome verified ready_ms origin_bytes origin_gets decision_ms rank_ms'.split()
def create_template():
    plan=list(frames())
    verify(plan)
    with (root/'day06-results-template.csv').open('w',encoding='utf-8',newline='') as out:
        w=csv.writer(out)
        w.writerow(fields)
        w.writerows([r[3],r[2]]+['']*7 for r in plan)
def q(xs,level):
    return sorted(xs)[max(0,math.ceil(len(xs)*level)-1)] if xs else None
def num(s):
    z=float(s)
    if not math.isfinite(z) or z<0: raise ValueError('Nonnegative, finite value required')
    return z
def count(s):
    z=int(s)
    if z<0:raise ValueError('No negative counts')
    return z
def load(path):
    plan=list(frames())
    verify(plan)
    index={(r[3],r[2]):r for r in plan}
    seen=set()
    data=defaultdict(list)
    with Path(path).open(encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f)
        if reader.fieldnames!=fields:raise ValueError('Use the kit template unchanged')
        for r in reader:
            k=(r['pair_id'],r['policy'])
            if k not in index or k in seen:raise ValueError(f'Unknown or repeated result {k}')
            seen.add(k)
            b,_,policy,_,_,_,_,primary=index[k]
            status=r['outcome']
            if status not in ['ok','failed','missed','timeout']:raise ValueError(f'Missing or invalid outcome at {k}')
            ok=status=='ok'
            if r['verified']!=str(int(ok)):raise ValueError(f'Inconsistent verification at {k}')
            ms=num(r['ready_ms']) if ok else None
            if ok and not 0<ms<=15000:raise ValueError('Use timeout outside 15 s')
            if not ok and r['ready_ms']:raise ValueError('Leave unsuccessful ready_ms blank')
            n=count(r['origin_bytes'])
            g=count(r['origin_gets'])
            if status=='missed' and (n or g):raise ValueError('A missed arrival was never launched')
            if n>0 and g==0:raise ValueError('Unaccounted origin payload')
            datum=dict(ok=int(ok),ms=ms,bytes=n,gets=g,decision=num(r['decision_ms']) if r['decision_ms'] else None,
                       rank=num(r['rank_ms']) if r['rank_ms'] else None)
            data[('all',policy,b)].append(datum)
            if primary:data[('burst',policy,b)].append(datum)
    if len(seen)!=len(plan):raise ValueError(f'Incomplete results: {len(seen)} of {len(plan)}')
    return data
def report(data):
    result={}
    for scope in ['burst','all']:
        byarm={}
        metrics={}
        for a in ['whole','frozen']:
            cells=[data[scope,a,b] for b in range(4100,4130)]
            flat=[r for cell in cells for r in cell]
            byarm[a]=dict(n=len(flat),success=sum(r['ok'] for r in flat)/len(flat),
                          origin_bytes=sum(r['bytes'] for r in flat),origin_gets=sum(r['gets'] for r in flat))
            for key in ['rank','decision']:
                v=[r[key] for r in flat if r[key] is not None]
                byarm[a][key+'_n']=len(v)
                byarm[a][key+'_p95']=q(v,.95)
            metrics[a]=[dict(p95=q([r['ms'] for r in cell if r['ok']],.95),
                             sensitivity=q([r['ms'] or 15000 for r in cell],.95),
                             success=sum(r['ok'] for r in cell)/len(cell)) for cell in cells]
        rng=random.Random(7190)
        resamples=[rng.choices(range(30),k=30) for _ in range(10000)]
        for a in byarm:
            rates=[v['success'] for v in metrics[a]]
            bs=[sum(rates[i] for i in ids)/30 for ids in resamples]
            byarm[a]['success_interval']=[q(bs,.025),q(bs,.975)]
        for key in ['p95','sensitivity']:
            if any(v[key] is None for a in metrics for v in metrics[a]):
                byarm[key+'_ratio']='inconclusive'
                continue
            ratios=[l[key]/w[key] for l,w in zip(metrics['frozen'],metrics['whole'])]
            samples=[statistics.median(ratios[i] for i in ids) for ids in resamples]
            byarm[key+'_ratio']=dict(median=statistics.median(ratios),upper95=q(samples,.95))
        for name,charge in [('origin_bytes',2*262144*30),('origin_gets',2*30)]:
            w=byarm['whole'][name]
            a=byarm['frozen'][name]
            byarm[name+'_reduction']=1-a/w if w else None
            byarm[name+'_reduction_seed_charged']=1-(a+charge)/w if w else None
        result[scope]=byarm
    return result
if __name__=='__main__':
    if sys.argv[1:]==['--template']:create_template()
    elif len(sys.argv)==2:print(json.dumps(report(load(sys.argv[1])),indent=2))
    else:raise SystemExit('Use --template or supply completed CSV path')

