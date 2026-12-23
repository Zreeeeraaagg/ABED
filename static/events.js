export class Events {
  constructor(runId, report) {
    this.run = runId;
    this.report = report;
  }
  start(rid, policy) {
    return {
      run_id:this.run, request_id:crypto.randomUUID(), transfer_id:crypto.randomUUID(),
      rid, policy, version:"unknown", source:"None", outcome:"failed",
      scheduled_ms:performance.now(), elapsed_ms:0, origin:0, peer:0, cache:0, discarded:0
    };
  }
  finish(event) {
    event.elapsed_ms = performance.now() - event.scheduled_ms;
    const data = Object.freeze({...event});
    fetch("/v1/events", {method:"POST", headers:{"Content-Type":"application/json"},
      body:JSON.stringify(data), keepalive:true}).catch(() => {});
    try { this.report?.(data); } catch { /* A UI observer cannot change a verified result. */ }
    return data;
  }
}

export function headersFor(event) {
  return {"X-ABED-Run-Id":event.run_id, "X-ABED-Request-Id":event.request_id,
    "X-ABED-Transfer-Id":event.transfer_id};
}
