import {series} from "./history.js";
export const weights=[.25,.25,.10,.15,.10,.10,.05];
export const policies=["first","random","v1","probe","no-explore","no-series"];
const clip=x=>Number.isFinite(x)?Math.max(0,Math.min(1,x)):.5;
const low=x=>Math.max(0,1-2*x);
function q(x){return .4*(1-Math.abs(2*x-1))+Math.max(0,2*x-1);}
export function score(values){
  const x=values.map(clip);
  return x.reduce((sum,v,i)=>sum+weights[i]*q(v),0)*(1-.5*Math.min(low(x[1]),low(x[5])));
}
export function features(p,h,ablate=false){
  const [s,t]=ablate?[.5,.5]:series(h.rates);
  return [h.rate==null?.5:Math.log2(Math.max(128,h.rate)/128)/6,h.r,
    1-p.age_ms/15000,1-h.rtt/200,p.free/4,s,t].map(clip);
}
export function rank(peers,history,policy,{version,self,random=Math.random}={}){
  const start=performance.now(),rows=[],excluded=[],ids=new Set();
  if(!policies.includes(policy))throw Error("Unknown selector");
  for(const p of peers){
    const id=p.peer_id;
    const why=!id||id===self?"self":ids.has(id)?"duplicate":p.consent!==true?"no consent":
      p.version!==version?"version":!p.session_epoch||!(p.age_ms>=0&&p.age_ms<15000)?"stale":
      !(p.free>0&&p.free<=4)?"full":rows.length===16?"limit":null;
    if(why){excluded.push({id,why});continue;}
    ids.add(id);
    const h=history.get(id);
    const x=features(p,h,policy==="no-series");
    const value=score(x);
    if(!["first","random","v1"].includes(policy)&&h.n&&value<.35){
      excluded.push({id,why:"score below 0.35",x,value});continue;
    }
    rows.push({p,id,x,value,priority:value,n:h.n,last:h.last??0,drop:h.drop});
  }
  const byScore=(a,b)=>b.priority-a.priority||a.id.localeCompare(b.id);
  let reason=policy;
  if(policy==="random"){
    for(let i=rows.length-1;i>0;i--){const j=Math.floor(random()*(i+1));[rows[i],rows[j]]=[rows[j],rows[i]];}
  }else if(policy==="v1")rows.sort(byScore);
  else if(policy!=="first"){
    const best=Math.max(1,...rows.map(r=>r.last));
    for(const r of rows)r.priority*=Math.sqrt(r.last/best);
    rows.sort(byScore);
    if(policy!=="no-explore"&&rows.length<=2){
      const unknown=rows.find(r=>!r.n);
      const dropped=rows.find(r=>r.drop);
      const test=unknown??(dropped&&rows.find(r=>r!==dropped));
      if(test){
        rows.splice(rows.indexOf(test),1);rows.unshift(test);
        reason=unknown?"unseen sender":"rate dropped by more than half";
        if(!unknown)history.get(dropped.id).drop=false;
      }
    }
  }
  return {policy,reason,rows,excluded,rank_ms:performance.now()-start};
}
