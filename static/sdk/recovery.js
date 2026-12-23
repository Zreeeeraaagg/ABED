import {chunkLength,readBody,verifyWhole} from "./integrity.js";
import {headersFor} from "../events.js";

export function holes(a) {
  const m=a.m, spans=[];
  for(let i=0;i<m.chunks.length;) {
    if(a.has(i)){i++;continue;}
    const first=i;
    while(i<m.chunks.length && !a.has(i))i++;
    spans.push({first,end:i,start:first*m.chunk_size,stop:Math.min(m.size,i*m.chunk_size)});
  }
  return spans;
}

export async function repair(a,event,signal,accept,account=()=>{}) {
  const m=a.m;
  for(const span of holes(a)) {
    signal.throwIfAborted();
    const headers=headersFor(event), tag='"'+m.version+'"';
    if(a.committed){
      headers.Range="bytes="+span.start+"-"+(span.stop-1);
      headers["If-Range"]=tag;
    }
    const res=await fetch("/v1/objects/"+m.version,{signal,headers,cache:"no-store",redirect:"error"});
    const whole=res.status===200;
    if((!whole && (res.status!==206 || !headers.Range ||
      res.headers.get("Content-Range")!=="bytes "+span.start+"-"+(span.stop-1)+"/"+m.size)) ||
      (whole && res.headers.has("Content-Range")) || res.headers.get("ETag")!==tag ||
      ![null,"identity"].includes(res.headers.get("Content-Encoding"))) {
      res.body?.cancel().catch(()=>{});
      throw Error("Origin unavailable, corrupt or wrong version. Try again.");
    }
    const size=whole?m.size:span.stop-span.start;
    account(size);
    try {
      const data=await readBody(res,size,true,signal);
      if(whole)await verifyWhole(m,data);
      // Bound concurrent digests to eight slices and drain the group before leaving.
      let group=[];
      const drain=async()=>{
        const results=await Promise.allSettled(group);
        group=[];
        const failed=results.find(r=>r.status==="rejected");
        if(failed)throw failed.reason;
      };
      for(let i=whole?0:span.first;i<(whole?m.chunks.length:span.end);i++){
        const start=i*m.chunk_size-(whole?0:span.start);
        const n=chunkLength(m,i);
        if(a.has(i))a.discard(n);
        else group.push(accept(i,data.subarray(start,start+n),"origin"));
        if(group.length===8)await drain();
      }
      await drain();
      if(whole)return;
    } finally {account(-size);}
  }
}
