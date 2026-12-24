export async function post(path,body,token,ms=150) {
  const headers={"Content-Type":"application/json"};
  if(token) headers.Authorization="Bearer "+token;
  const r=await fetch("/v1/"+path,{method:"POST",headers,body:JSON.stringify(body),
    signal:AbortSignal.timeout(ms),cache:"no-store",keepalive:true});
  if(!r.ok) throw Error("Tracker "+r.status);
  return r.json();
}

export function observe(m,id,net,memory) {
  const body={rid:m.rid,version:m.version,request_id:id,
    cache_state:memory?"memory":"unknown",consent:Boolean(net?.token)};
  const start=performance.now();
  return post("loads",body,net?.token).catch(()=>({mode:"normal",peers:[],offline:true}))
    .then(d=>({...d,decision_ms:performance.now()-start}));
}

export async function reserve(net,peer,id,cancel,attempt_id) {
  const token=net.token;
  const reservation={request_id:id,attempt_id,version:net.manifest.version,
    peer_id:peer.peer_id,session_epoch:peer.session_epoch};
  const call=op=>post("reservations"+op,reservation,token,350);
  const {lease_id}=await call("");
  let active=true;
  const interval=setInterval(()=>call("/renew").catch(()=>{if(active)cancel();}),3000);
  return {reservation,lease_id,release(){
    if(!active)return;
    active=false;
    clearInterval(interval);
    return call("/release").catch(()=>{});
  }};
}

export async function connect(net) {
  const generation=net.generation;
  const {token}=await post("enroll",{consent:true},null,2000);
  if(net.generation!==generation)throw Error("Closed");
  const ws=new WebSocket(location.origin.replace(/^http/,"ws")+"/v1/signal");
  net.ws=ws;
  ws.onopen=()=>ws.send(JSON.stringify({type:"HELLO",token}));
  ws.onclose=()=>{
    if(net.ws!==ws)return;
    net.reset();
    net.onStatus("Disconnected · retrying");
    net.retry=setTimeout(()=>connect(net).catch(()=>{if(generation===net.generation && !net.ws) ws.oncloseRetry();}),1200);
  };
  ws.oncloseRetry=()=>{
    if(generation===net.generation && !net.ws)
      net.retry=setTimeout(()=>connect(net).catch(ws.oncloseRetry),2400);
  };
  ws.onmessage=e=>{
    const msg=JSON.parse(e.data);
    if(net.ws===ws && msg.type==="OFFER" && msg.reservation.version===net.manifest.version &&
      msg.reservation.session_epoch===net.epoch && net.links.size<4 && net.getFile())
      net.serve(msg,ws).catch(()=>{});
  };
  const hello=await net.message("READY",3000);
  if(net.ws!==ws)throw Error("Closed");
  net.self=hello.peer_id;
  net.token=token;
  net.epoch=hello.session_epoch;
  net.heartbeat=setInterval(()=>{if(ws.readyState===1)ws.send('{"type":"HEARTBEAT"}');},5000);
  net.rotate=setTimeout(()=>ws.close(),3500000);
  net.advertise();
}
