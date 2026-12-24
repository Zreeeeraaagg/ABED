const mean=xs=>xs.reduce((a,b)=>a+b,0)/xs.length;
const ema=(old,x)=>old==null?x:.75*old+.25*x;
export class History {
  records=new Map();
  seen=new Map();
  get(id,now=performance.now()){
    const h=this.records.get(id);
    if(h && now-h.at<120000)return h;
    return {r:.75,rates:[],n:0};
  }
  update(a,now=performance.now()){
    if(!a.attempt || this.seen.has(a.attempt))return false;
    this.seen.set(a.attempt,now);
    if(this.seen.size>4096)this.seen.delete(this.seen.keys().next().value);
    if(["canceled","conflict","unused"].includes(a.outcome))return false;
    const h=this.get(a.peer,now);
    const ok=a.outcome==="complete" && a.bytes>0;
    h.r=ema(h.r,Number(ok));
    h.n++; h.at=now;
    if(Number.isFinite(a.ping_ms)&&a.ping_ms>=0)h.rtt=ema(h.rtt,a.ping_ms);
    const speed=ok && a.active_ms>0 ? 8*a.bytes/a.active_ms:0;
    h.drop=Boolean(h.last && speed<h.last/2);
    h.last=speed;
    if(speed>0&&Number.isFinite(speed)){
      h.rate=ema(h.rate,speed);
      h.rates=[...h.rates,speed].slice(-8);
    }
    this.records.set(a.peer,h);
    if(this.records.size>128)this.records.delete(this.records.keys().next().value);
    return true;
  }
}
export function series(xs){
  const n=xs.length;
  if(n<2)return [.5,.5];
  const m=mean(xs),sd=Math.sqrt(xs.reduce((a,b)=>a+(b-m)**2,0)/(n-1));
  const k=Math.floor(n/2),old=mean(xs.slice(0,k)),recent=mean(xs.slice(-k));
  return [1/(1+sd/Math.max(m,1)),n<4?.5:.5+.5*(recent-old)/Math.max(old,1)];
}
