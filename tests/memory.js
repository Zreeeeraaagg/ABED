async () => {
  const {Delivery}=await import("/static/sdk/client.js");
  const {CACHE_NAME}=await import("/static/sdk/cache.js");
  const sdk=new Delivery();
  const log=[];
  for(const rid of ["sample8m","notice","sample8m","timetable","notice"]) {
    const result=await sdk.load(rid);
    const d=sdk.diagnostics();
    if(d.retainedBytes>16777216 || d.entries>2 || d.activeBuffers!==0 || d.transfers!==0)
      throw Error("Retained cache or outstanding work grew beyond its budget");
    log.push({rid,size:result.blob.size,source:result.source,tier:result.tier,...d});
  }
  if(log[1].retainedBytes!==16777216 || log[2].tier!=="memory" ||
      log[3].keys.some(k=>k.includes("/notice/")) || log[3].retainedBytes!==8388608+22238)
    throw Error("Wrong two-object LRU order");
  const keys=(await (await caches.open(CACHE_NAME)).keys()).map(r=>new URL(r.url).pathname);
  if(keys.length>2)throw Error("Unbounded persistent copies");
  sdk.clearMemory();
  if(sdk.diagnostics().retainedBytes!==0)throw Error("Retained data after memory clear");
  return {log,persistent:keys,afterClear:sdk.diagnostics()};
}
