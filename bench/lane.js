async ({role,seed,order,selector})=>{
  const {Delivery,manifestFor}=await import("/static/sdk/client.js");
  const {History}=await import("/static/sdk/history.js");
  const sdk=window.sdk=new Delivery();
  const m=await manifestFor("notice");
  await sdk.join(m);
  if(role==="seed"){
    await sdk.load("notice",{policy:"whole"});
    const send=RTCDataChannel.prototype.send;
    RTCDataChannel.prototype.send=function(data){
      if(window.delay && data instanceof ArrayBuffer)
        return setTimeout(()=>{if(this.readyState==="open")send.call(this,data)},window.delay);
      return send.call(this,data);
    };
    return sdk.sessionId;
  }
  window.reset=(args)=>{
    sdk.history=new History();
    let n=args.seed;
    sdk.random=()=>((n=Math.imul(1664525,n)+1013904223>>>0)/4294967296);
    sdk.selector=args.selector;
  };
  reset({seed,selector});
  const real=fetch;
  // Keep first-available control independent of heartbeat renewal ordering.
  window.fetch=async(url,opts)=>{
    const r=await real(url,opts);
    if(url!=="/v1/loads"||!r.ok)return r;
    const data=await r.json();
    data.peers.sort((a,b)=>order.indexOf(a.peer_id)-order.indexOf(b.peer_id));
    return Response.json(data);
  };
  window.measure=async({id,resource="notice",policy="auto",manual=false,lag=0})=>{
    const t=performance.now();
    const open=document.createElement("a");
    open.textContent="Waiting";document.body.prepend(open);
    try{
      const r=await sdk.load(resource,{trial:{id},policy,manual,parallel:1,consent:true,deadlineMs:Math.max(1,15000-lag)});
      const href=URL.createObjectURL(r.blob);
      open.href=href;open.textContent="Open verified file";open.download=resource;
      await new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done)));
      const elapsed=performance.now()-t;
      URL.revokeObjectURL(href);
      const c=r.choice;
      const name=id=>order.indexOf(id);
      return {outcome:elapsed+lag>15000?"timeout":"ok",verified:true,ms:elapsed,
        request_id:id,version:r.version,peer:r.event.peer,origin:r.event.origin,discarded:r.event.discarded,
        source:r.source,mode:r.control?.mode,window_count:r.control?.window_count,epoch:r.control?.mode_epoch,
        decision_ms:r.control?.decision_ms,rank_ms:c?.rank_ms,reason:c?.reason,
        picked:r.attempts.length?name(r.attempts[0].peer):null,
        candidates:c?.rows.map(x=>({sender:name(x.id),score:x.value,x:x.x,updated:x.updated})),
        attempts:r.attempts.map(a=>({sender:name(a.peer),stage:a.stage,elapsed:a.total_ms,setup:a.setup_ms,ping:a.ping_ms,active:a.active_ms,bytes:a.bytes,outcome:a.outcome}))};
    }catch(e){return {outcome:e.name==="TimeoutError"?"timeout":"failed",request_id:id,verified:false,ms:performance.now()-t,error:e.name};}
    finally{open.remove();}
  };
}
