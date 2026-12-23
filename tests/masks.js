async () => {
  const {Assembler,digest}=await import("/static/sdk/integrity.js");
  const {repair}=await import("/static/sdk/recovery.js");
  const {parse,frame}=await import("/static/sdk/channel.js");
  const m=await (await fetch("/api/manifest")).json(),url="/v1/objects/"+m.version;
  const original=window.fetch.bind(window);
  const file=new Uint8Array(await (await original(url)).arrayBuffer());
  const signal=new AbortController().signal;
  let requests=[],fault="";
  window.fetch=async (path,opts)=>{
    requests.push(opts.headers.Range??"whole");
    if(fault==="whole")return original(path);
    if(fault){
      const r=await original(path,opts);
      const headers=new Headers(r.headers);
      if(fault==="span")headers.set("Content-Range","bytes 1-2/22238");
      if(fault==="etag")headers.set("ETag",'"bad"');
      if(fault==="encoding")headers.set("Content-Encoding","gzip");
      let data=new Uint8Array(await r.arrayBuffer());
      if(fault==="content")data[0]^=1;
      if(fault==="short")data=data.slice(0,-1);
      return new Response(data,{status:206,headers});
    }
    return original(path,opts);
  };
  const fill=async (a,i,data,src)=>{
    const result=await a.acceptChunk(i,a.claim(i),data,src);
    if(result!=="accepted")throw Error(result);
  };
  const bytes=i=>file.slice(i*4096,(i+1)*4096);
  async function run(mask){
    const a=new Assembler(m);
    for(let i=0;i<6;i++)if(mask&(1<<i))await fill(a,i,bytes(i),"peer");
    requests=[];
    await repair(a,{},signal,(...args)=>fill(a,...args));
    const blob=await a.finish();
    return {mask,...a.counts,requests:requests.join("|"),digest:await digest(await blob.arrayBuffer())};
  }
  const rows=[];
  for(let i=0;i<64;i++)rows.push(await run(i));
  fault="whole";
  const duplicate=await run(5);
  if(duplicate.discarded!==8192||duplicate.origin!==14046||requests.length!==1)throw Error("Duplicate debit");
  for(fault of ["span","etag","encoding","content","short"]){
    let caught=false;
    try{await run(1);}catch{caught=true;}
    if(!caught)throw Error("Accepted "+fault);
  }
  fault="";
  let unlock;
  const a=new Assembler(m,async data=>{
    if(!unlock)await new Promise(r=>unlock=r);
    return digest(data);
  });
  const g=a.claim(0),old=a.acceptChunk(0,g,bytes(0),"peer");
  a.invalidate(0,g);
  await repair(a,{},signal,(...args)=>fill(a,...args));
  unlock();
  if(await old!=="stale" || a.counts.peer || a.counts.origin!==22238)throw Error("Late commit");
  await a.finish();
  const packet=frame(0x1020304,0,bytes(0));
  if(new Uint8Array(packet).slice(2,6).join()!=="1,2,3,4")throw Error("Endianness");
  for(const offset of [0,1,6,10]){
    const copy=packet.slice(0);
    new Uint8Array(copy)[offset]=255;
    let rejected=false;
    try{parse(copy,m);}catch{rejected=true;}
    if(!rejected)throw Error("Frame validation");
  }
  window.fetch=original;
  return {rows,duplicate,race:a.counts};
}
