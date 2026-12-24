import {chunkLength} from "./integrity.js";
import {parse,send} from "./channel.js";

function predicted(p,n){return p.rtt+(p.queued+n)/p.rate;}

// A generation stays owned during asynchronous hashing. Revoke before reassignment.
function run(peers,a,signal,credit,progress){
  const m=a.m;
  const pending=[];
  for(let i=0;i<m.chunks.length;i++)if(!a.has(i))pending.push(i);
  return new Promise(resolve=>{
    let done=false;
    function retire(p,reason){
      if(!p.live)return;
      p.live=false;
      p.log.outcome=reason==="complete"&&!p.log.bytes?"unused":reason;
      p.log.active_ms=p.last?p.last-p.began:0;
      p.log.total_ms=performance.now()-p.start;
      clearTimeout(p.timer);
      p.channel.onclose=p.channel.onerror=p.channel.onmessage=null;
      for(const {i,g} of p.jobs.values()){
        // A bad hash already invalidates its generation inside Assembler.
        a.invalidate(i,g);
        if(!a.has(i))pending.push(i);
      }
      p.jobs.clear();
      p.release=p.close();
    }
    function stop(){
      done=true;
      signal.removeEventListener("abort",stop);
      for(const p of peers)retire(p,signal.aborted?"canceled":"complete");
      resolve();
    }
    function fail(p,reason){
      retire(p,reason);
      pump();
    }
    function reset(p){
      clearTimeout(p.timer);
      if(p.jobs.size)p.timer=setTimeout(()=>fail(p,"no progress"),500);
    }
    function pump(){
      if(done)return;
      if(signal.aborted || a.committed===m.chunks.length || !peers.some(p=>p.live))return stop();
      while(pending.length){
        const i=pending[0],n=chunkLength(m,i);
        const p=peers.filter(x=>x.live&&x.jobs.size<credit).sort((x,y)=>predicted(x,n)-predicted(y,n))[0];
        if(!p)return;
        pending.shift();
        const seq=++p.seq;
        p.began??=performance.now();
        p.jobs.set(seq,{i,g:a.claim(i),sent:performance.now(),n});
        p.queued+=n;
        p.log.peak=Math.max(p.log.peak,p.jobs.size);
        if(p.jobs.size===1)reset(p);
        try{send(p.pc,p.channel,JSON.stringify({seq,index:i,lease:p.lease.lease_id,version:m.version}));}
        catch{return fail(p,"send failed");}
      }
    }
    signal.addEventListener("abort",stop,{once:true});
    for(const p of peers){
      Object.assign(p,{seq:0,jobs:new Map(),queued:0,rate:1048576,rtt:.01,live:true});
      p.channel.onclose=p.channel.onerror=()=>fail(p,"closed");
      p.channel.onmessage=async e=>{
        if(!p.live)return;
        try{
          const {seq,index,data}=parse(e.data,m);
          p.log.received+=data.byteLength;
          const job=p.jobs.get(seq);
          if(!job||job.hashing){a.discard(data.byteLength);return;}
          if(job.i!==index)throw Error("Wrong index");
          job.hashing=true;
          p.log.first_ms??=performance.now()-p.start;
          const elapsed=Math.max(.0001,(performance.now()-job.sent)/1000);
          const result=await a.acceptChunk(index,job.g,data,"peer");
          if(!p.live)return;
          if(result!=="accepted")throw Error(result);
          p.jobs.delete(seq);
          p.queued-=job.n;
          p.last=performance.now();
          p.log.bytes+=job.n;
          p.log.indices.push(index);
          p.rtt=Math.min(p.rtt,elapsed);
          p.rate=.75*p.rate+.25*job.n/elapsed;
          reset(p);
          progress();
          pump();
        }catch(err){if(p.live)fail(p,err.message);}
      };
    }
    pump();
  });
}

export async function schedule(net,a,peers,owner,signal,credit,progress,until,attempts,parallel=2){
  const todo=peers.slice(0,parallel+1);
  async function start(peer){
    const start=performance.now();
    const log={attempt:crypto.randomUUID(),request_id:owner.request_id,peer:peer.peer_id,credit,bytes:0,received:0,peak:0,indices:[]};
    attempts.push(log);
    try{
      const link=await net.open(peer,owner.request_id,signal,until,log.attempt);
      log.ping_ms=link.ping_ms;
      log.setup_ms=performance.now()-start;
      log.attempt=link.lease.reservation.attempt_id;
      return {...link,start,log};
    }catch(err){
      log.stage=err.stage;
      log.outcome=signal.aborted?"canceled":err.message==="Tracker 409"?"conflict":"setup failed";
      log.total_ms=performance.now()-start;
    }
  }
  let count=parallel;
  while(todo.length && !signal.aborted && a.committed<a.m.chunks.length && performance.now()<until){
    const ready=(await Promise.all(todo.splice(0,count).map(start))).filter(Boolean);
    count=1;
    if(ready.length){
      try{await run(ready,a,signal,credit,progress);}
      finally{for(const p of ready)if(p.live!==false)p.close();}
    }
    if(attempts.length>=3)break;
  }
}
