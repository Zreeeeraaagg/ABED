"""Independent numerical checks against the live browser module."""

import json
import random
import unittest
import sys
import math
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from labstack import Lab, ROOT
from playwright.sync_api import sync_playwright

out = ROOT / "reports/day05"


def oracle(xs):
    x = [max(0, min(1, v)) for v in xs]
    utilities = [0.8 * v if v <= 0.5 else 1.2 * v - 0.2 for v in x]
    return (
        sum(w * v for w, v in zip((25, 25, 10, 15, 10, 10, 5), utilities))
        / 100
        * (0.5 + min(0.5, max(x[1], x[5])))
    )


class Score(unittest.TestCase):
    def test_numeric(self):
        rng = random.Random(5005)
        vectors = [[0.75, 1, 0.5, 0.5, 0.5, 1, 0.5]] + [
            [rng.uniform(-0.2, 1.2) for _ in range(7)] for _ in range(4096)
        ]
        with Lab() as lab, sync_playwright() as pw:
            u, _ = lab.worker()
            b = pw.chromium.launch()
            p = b.new_page()
            p.goto(u)
            report = p.evaluate(
                """async vectors=>{
          const {score,rank,features,policies}=await import('/static/sdk/aace.js');
          const {History,series}=await import('/static/sdk/history.js');
          const h=new History();
          const must=x=>{if(!x)throw Error("Invariant failed")};
          const fail={attempt:'a',peer:'lost',outcome:'corrupt',bytes:100};
          must(h.update(fail)&&!h.update(fail)&&h.get('lost').r===.5625);
          h.update({...fail,attempt:'b',outcome:'canceled'});
          must(h.get('lost').r===.5625);
          const peer={peer_id:'x',version:'v',session_epoch:'e',consent:true,free:4,age_ms:0};
          const opts={self:'self',version:'v'};
          must(features(peer,h.get('x')).join()==='0.5,0.75,1,0.5,1,0.5,0.5');
          const bad=[{peer_id:'self'},{free:0},{age_ms:15000},{version:'old'},{consent:false},{session_epoch:''}].map((v,i)=>({...peer,peer_id:String(i),...v}));
          const ps=Array.from({length:17},(_,i)=>({...peer,peer_id:'p'+i}));
          for(const policy of policies)must(rank([...bad,...ps],h,policy,opts).excluded.length===7);
          const two=ps.slice(0,2);
          function success(id,n){
            h.update({attempt:crypto.randomUUID(),peer:id,bytes:n,active_ms:8,ping_ms:12,outcome:"complete"});
          }
          success('p0',5000);
          must(rank(two,h,'probe',opts).rows[0].id==='p1');
          success('p1',3000);success('p0',1500);
          must(rank(two,h,'probe',opts).reason.includes('dropped')&&!h.get('p0').drop);
          must(h.get('p0').rate===4125&&h.get('p0').rtt===12);
          must(series([4,4,2,2])[1]===.25);
          const values=vectors.map(score);
          for(let i=0;i<7;i++)for(const v of vectors.slice(1,501)){
            const more=[...v];more[i]+=.01;must(score(more)+1e-12>=score(v));
          }
          const timing=[];
          for(let j=0;j<3000;j++)timing.push(rank(ps.slice(0,16),h,'probe',opts).rank_ms);
          return {values,timing};
        }""",
                vectors,
            )
            b.close()
        result = report["values"]
        delta = max(abs(x - oracle(v)) for x, v in zip(result, vectors))
        p95 = sorted(report["timing"])[math.ceil(0.95 * len(report["timing"])) - 1]
        assert abs(result[0] - 0.685) < 1e-10 and delta < 1e-10 and p95 <= 5, (
            result[0],
            delta,
            p95,
        )
        out.mkdir(exist_ok=True, parents=True)
        (out / "vectors.json").write_text(
            json.dumps(
                dict(
                    seed=5005,
                    reference=result[0],
                    additional=4096,
                    max_error=delta,
                    rank_p95=p95,
                    **report,
                )
            )
        )
        print(
            "Reference", result[0], "max error", delta, "rank p95", p95, file=sys.stderr
        )


if __name__ == "__main__":
    unittest.main()
