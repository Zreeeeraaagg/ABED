"""Generate the proposed Day 6 plan only. No traffic is sent."""
import csv, random, hashlib, json
from pathlib import Path
root=Path(__file__).parent
def frames():
    planned=[(ms,'notice') for ms in (*range(0,30000,2000),*range(30000,60000,250),*range(60000,100000,4000))]
    planned.extend((ms,'timetable') for ms in range(0,100000,10000))
    for block in range(4100,4130):
        policies=['whole','frozen']
        rng=random.Random(block)
        rng.shuffle(policies)
        order=sorted(planned)
        clients=list(range(4))
        rng.shuffle(clients)
        for arm_idx,policy in enumerate(policies):
            offsets=dict(notice=0,timetable=2)
            for i,(ms,resource) in enumerate(order):
                client=clients[offsets[resource]%4]
                offsets[resource]+=1
                yield (block,arm_idx+1,policy,f'{block}-{i:03d}',ms,resource,client,int(resource=='notice' and 30000<=ms<60000))
def verify(data):
    assert len(data)==9300
    assert len(set((row[3],row[2]) for row in data))==len(data)
    for b in range(4100,4130):
        pair=[]
        for a in ('whole','frozen'):
            records=[r[3:] for r in data if r[0]==b and r[2]==a]
            assert len(records)==155
            assert sum(r[-1] for r in records)==120
            assert sum(r[2]=='timetable' for r in records)==10
            pair.append(records)
        assert pair[0]==pair[1]
if __name__=='__main__':
    out=root/'day06-arrivals.csv'
    data=list(frames())
    verify(data)
    with out.open('w',encoding='utf-8',newline='') as f:
        w=csv.writer(f)
        w.writerow('block arm_order policy pair_id offset_ms resource browser_lane primary'.split())
        w.writerows(data)
    print('Paired plan verified. Scheduled loads',len(data),'Primary arrivals',sum(r[-1] for r in data))
    print('SHA-256',hashlib.sha256(out.read_bytes()).hexdigest())

