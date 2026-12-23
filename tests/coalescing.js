async () => {
  const {Delivery} = await import("/static/sdk/client.js");
  const terminals=[];
  const sdk=new Delivery(crypto.randomUUID(),e=>terminals.push(e));
  const check=(v,why)=>{if(!v)throw Error(why);};
  const native=window.fetch.bind(window);
  let physical=0, interrupted=0, release, entered, arrivals=0;
  let gate, started;
  function reset() {
    gate=new Promise(resolve=>release=resolve);
    started=new Promise(resolve=>entered=resolve);
  }
  window.fetch=async (url,opts) => {
    if(String(url).startsWith("/v1/loads")) arrivals++;
    if(String(url).startsWith("/v1/objects/")) {
      physical++;
      entered();
      await new Promise((resolve,reject)=>{
        const cancel=()=>{interrupted++;reject(opts.signal.reason);};
        opts.signal.addEventListener("abort",cancel,{once:true});
        gate.then(()=>{opts.signal.removeEventListener("abort",cancel);resolve();});
      });
    }
    return native(url,opts);
  };
  try {
    reset();
    const c=new AbortController();
    const p=sdk.load("notice",{policy:"whole",signal:c.signal}).catch(e=>e.name);
    const second=sdk.load("notice",{policy:"whole"});
    await started;
    c.abort();
    check(await p==="AbortError","Wrong cancellation");
    release();
    const good=await second;
    check(good.blob.size===262144 && good.event.origin===262144 && physical===1,"Survivor did not complete");
    check(terminals[0].transfer_id===terminals[1].transfer_id,"Different transfer IDs");
    check(terminals[0].request_id!==terminals[1].request_id,"Lost request identity");
    reset();
    const fanout=Array.from({length:32},()=>sdk.load("notice",{policy:"whole"}));
    await started;
    release();
    const all=await Promise.all(fanout);
    check(physical===2 && all.filter(v=>!v.event.shared).length===1,"Multiple charges");
    check(all.reduce((n,v)=>n+v.event.origin,0)===262144,"Network accounting mismatch");
    reset();
    const both=[new AbortController(),new AbortController()];
    const ops=both.map(c=>sdk.load("notice",{policy:"whole",signal:c.signal}).catch(e=>e.name));
    await started;
    both.forEach(c=>c.abort());
    check((await Promise.all(ops)).every(n=>n==="AbortError") && interrupted===1,"Shared abort failed");
    release();
    reset();
    const late=sdk.load("notice",{policy:"whole",deadlineMs:500}).catch(e=>e.name);
    await started;
    check(await late==="TimeoutError" && interrupted===2,"Deadline did not cancel");
    release();
    reset();
    const retry=sdk.load("notice",{policy:"whole"});
    await started;
    release();
    check((await retry).blob.size===262144,"Retry failed");
    const diag=sdk.diagnostics();
    check(diag.transfers===0 && diag.manifestReads===0 && diag.activeBuffers===0,"Pending work leaked");
    check(terminals.length===38 && arrivals===38 && new Set(terminals.map(v=>v.request_id)).size===38,"Lost logical load");
    return {physical,interrupted,arrivals,diag,terminals};
  } finally {window.fetch=native;}
}
