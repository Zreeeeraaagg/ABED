async () => {
  const {Assembler, digest, validateManifest} = await import("/static/sdk/integrity.js");
  const {manifestFor} = await import("/static/sdk/client.js");
  const m = await manifestFor("timetable");
  const body = await (await fetch("/v1/objects/" + m.version)).arrayBuffer();
  const part = i => body.slice(i*4096,(i+1)*4096);
  const summary = {trials:0,accepted:0,stale:0,corrupt:0,finalMatches:0,invalidManifests:0,orders:[]};
  const check = (v,why) => { if (!v) throw Error(why); };
  const expect = (actual,expected) => {
    check(actual===expected,actual+" != "+expected);
    summary[actual]++;
  };
  for (const change of [{version:"x"},{schema:2},{size:-1},{size:8388609},{size:NaN},
      {size:4.5},{chunks:[]},{chunks:Array(6)},{chunk_size:1},{rid:"notice"},{mime:"text/html"}]) {
    try { validateManifest({...m,...change},m.rid); }
    catch { summary.invalidManifests++; }
  }
  check(summary.invalidManifests===11,"Bad manifest was accepted");
  function* permutations(prefix, remaining) {
    if (!remaining.length) yield prefix;
    for (const item of remaining)
      yield* permutations([...prefix, item], remaining.filter(n => n !== item));
  }
  const orders = Array.from(permutations([], [2,1,5,4,3,0]));
  for (const [trial, indices] of orders.entries()) {
    let release;
    const pause = new Promise(r=>release=r);
    let first=true;
    const a = new Assembler(m, async bytes => {
      if (first) { first=false; await pause; }
      return digest(bytes);
    });
    const [i, j, ...others]=indices;
    const old=a.claim(i);
    const pending=a.acceptChunk(i,old,part(i),"peer");
    expect(await a.acceptChunk(i,old,part(i),"peer"),"stale");
    check(a.invalidate(i,old),"Could not replace old owner");
    const next=a.claim(i);
    expect(await a.acceptChunk(i,next,part(i),"origin"),"accepted");
    release();
    expect(await pending,"stale");
    expect(await a.acceptChunk(i,next,part(i),"peer"),"stale");
    const bad=part(j);
    new Uint8Array(bad)[0]^=255;
    expect(await a.acceptChunk(j,a.claim(j),bad,"peer"),"corrupt");
    if(trial%2===0) expect(await a.acceptChunk(j,a.claim(j),bad.slice(1),"origin"),"corrupt");
    const bytes=part(j);
    const op=a.acceptChunk(j,a.claim(j),bytes,"peer");
    new Uint8Array(bytes).fill(0);
    expect(await op,"accepted");
    await Promise.all(others.map(async n => expect(await a.acceptChunk(n,a.claim(n),part(n),"peer"),"accepted")));
    check(a.committed===6 && a.counts.origin+a.counts.peer===22238,"Duplicate accounting");
    check(await digest(await (await a.finish()).arrayBuffer())===m.version,"Corrupt output");
    summary.finalMatches++;
    summary.trials++;
    summary.orders.push(indices);
  }
  check(new Set(summary.orders.map(o=>o.join(","))).size===720,"Not every permutation ran");
  const incomplete=new Assembler(m);
  let rejects=0;
  for (const op of [()=>incomplete.claim(-1),()=>incomplete.claim(6),()=>incomplete.claim(0.1),()=>incomplete.finish()])
    try { await op(); } catch { rejects++; }
  check(rejects===4,"Bounds or incomplete commit failed");
  return summary;
}
