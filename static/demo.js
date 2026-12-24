import {Delivery,manifestFor} from "./sdk/client.js";
const el=id=>document.getElementById(id);
const show=(k,x)=>{el(k).textContent=x};
const pause=ms=>new Promise(r=>setTimeout(r,ms));
const points=[],totals=[0,0,0],names=["origin","peer","cache"];
let active,hot,quiet,clients=[],link,completed=0,peerTime=-Infinity,started,previous;
const fmt=n=>n<1024?n+" B":(n/1024).toLocaleString(undefined,{maximumFractionDigits:1})+" KiB";
function record(message){
  const li=document.createElement("li"),time=document.createElement("time");
  time.textContent=started==null?"Ready":"+"+((performance.now()-started)/1000).toFixed(1)+" s";
  li.append(time,message);el("events").prepend(li);
  if(el("events").children.length>5)el("events").lastChild.remove();
}
let detectedEpoch;
function detection(d){
  if(d.mode!=="assisted"||d.mode_epoch===detectedEpoch)return;
  detectedEpoch=d.mode_epoch;
  hot={...hot,...d};
  show("count",d.window_count);show("epoch",d.mode_epoch);
  show("state","Flash detected");el("state").dataset.mode="assisted";
  const text="Flash detected · "+d.window_count+" loads / 10 s";
  show("trigger",text);
  record(text);
}
function step(index,text){
  Array.from(el("steps").children).forEach((item,i)=>item.className=i<index?"pass":i===index?"live":"");
  show("detail",text);
}
function draw(){
  const t=performance.now(),max=Math.max(16,...points.map(p=>p.a),...points.map(p=>p.b));
  const x=p=>685-650*(t-p.t)/60000,y=n=>178-158*n/max;
  let grid="";
  for(const n of new Set([0,4,8,12,max])){
    grid+='<text x="4" fill="#b0cedc" y="'+(y(n)+4)+'">'+n+'</text><line x1="35" x2="685" y1="'+y(n)+'" y2="'+y(n)+'" stroke="'+(n===8?'#ffc577':'#34516a')+'" '+(n===8?'stroke-dasharray="5 4"':'')+'/>';
  }
  el("grid").innerHTML=grid;
  for(const [field,id] of [["a","hot"],["b","quiet"]]){
    let path="M"+x(points[0])+" "+y(points[0][field]);
    for(const p of points)path+=" H"+x(p)+" V"+y(p[field]);
    el(id).setAttribute("d",path);
    if(id==="hot")el("area").setAttribute("d",path+" L685 178 H"+x(points[0])+" Z");
  }
}
async function poll(){
  try{
    const read=rid=>fetch("/v1/status/"+rid,{cache:"no-store",signal:AbortSignal.timeout(1200)}).then(r=>r.json());
    const [latest,other]=await Promise.all(["notice","timetable"].map(read));
    if(hot?.server_ms>latest.server_ms && latest.ready)return;
    hot=latest;quiet=other;
    if(!hot.ready||!quiet.ready)throw Error();
    const assisted=hot.mode==="assisted";
    const peer=assisted && hot.holders && performance.now()-peerTime<2500;
    el("state").dataset.mode=peer?"peer":hot.mode;
    show("state",!assisted?"Normal":hot.cooldown_ms!=null?"Cooling · "+Math.ceil(hot.cooldown_ms/1000)+" s":peer?"Mitigation active":hot.holders?"Flash detected":"Flash · HTTP fallback");
    show("count",hot.window_count);show("other",quiet.mode);show("epoch",hot.mode_epoch);show("holders",hot.holders);
    if(assisted)detection(hot);
    else if(previous!==hot.mode)record("Normal traffic");
    previous=hot.mode;
    points.push({a:hot.window_count,b:quiet.window_count,t:performance.now()});
    while(points[0].t<performance.now()-60000)points.shift();
    draw();
    if(!active){
      el("go").disabled=assisted||hot.window_count>0||!window.RTCPeerConnection;
      if(!window.RTCPeerConnection)show("detail","WebRTC unavailable. Use Chromium for this demo.");
      else if(el("go").disabled)show("detail","Waiting for a quiet start. Stop other notice loads.");
      else if(!completed)show("detail","Ready · trigger at 8 loads in 10 seconds");
    }
  }catch{
    hot=null;el("go").disabled=true;show("state","Tracker offline");el("state").dataset.mode="offline";
    show("detail","HTTP remains available in the resource lab.");
  }finally{setTimeout(poll,400);}
}
function payment(event){
  if(event.outcome!=="ok")return;
  if(event.peer){
    peerTime=performance.now();
    if(hot?.mode==="assisted"&&hot.holders){
      show("state","Mitigation active");el("state").dataset.mode="peer";
    }
  }
  completed++;
  names.forEach((n,i)=>{totals[i]+=event[n];show(n,fmt(totals[i]));});
  const all=totals.reduce((a,b)=>a+b,0);
  Array.from(el("meter").children).forEach((item,i)=>item.style.width=100*totals[i]/all+"%");
  show("done",completed);
}
function clean(){
  for(const c of clients)c.leave();
  clients=[];
}
function cancel(){active?.abort();clean();}
el("stop").onclick=cancel;
window.addEventListener("pagehide",()=>{cancel();if(link)URL.revokeObjectURL(link);});
el("go").onclick=async()=>{
  if(active)return;
  const ctrl=active=new AbortController(),signal=ctrl.signal;
  const until=async(test,ms=5000)=>{
    const timeout=performance.now()+ms;
    while(!test()){
      signal.throwIfAborted();
      if(performance.now()>timeout)throw Error("Tracker did not settle. Check the other tabs.");
      await pause(100);
    }
    signal.throwIfAborted();
  };
  const client=()=>{const c=new Delivery(crypto.randomUUID(),e=>{if(!signal.aborted)payment(e);});c.onDecision=d=>{if(!signal.aborted)detection(d);};clients.push(c);return c;};
  el("go").disabled=true;el("stop").disabled=false;
  started=performance.now();peerTime=-Infinity;completed=0;totals.fill(0);el("events").replaceChildren();
  for (const name of names)show(name,"0 B");
  for (const item of el("meter").children)item.style.width="0%";
  show("done",0);detectedEpoch=null;show("trigger","");
  el("open").hidden=true;el("go").dataset.result="running";
  if(link)URL.revokeObjectURL(link);
  show("summary","Preparing a fresh verified sender…");
  try{
    step(0,"Downloading 256 KiB from the origin.");
    const m=await manifestFor("notice",signal);
    const seed=client();
    await seed.join(m);
    const file=await seed.load("notice",{policy:"whole",signal});
    el("open").href=link=URL.createObjectURL(file.blob);
    el("open").hidden=false;
    record("Origin · "+fmt(file.event.origin));
    await until(()=>hot?.holders===1);
    await pause(1000);
    step(1,"Checking the same file without another asset GET.");
    const cached=await seed.load("notice",{signal});
    if(cached.event.cache!==m.size)throw Error("Cache check failed");
    record("Memory hit · zero origin bytes");
    const lanes=Array.from({length:4},client);
    await Promise.all(lanes.map(c=>c.join(m)));
    await pause(1000);
    signal.throwIfAborted();
    step(2,"Sending a new, uncached request every 250 ms.");
    record("Burst started · 4 loads/s");
    const fetchOne=(i)=>lanes[i%4].load("notice",{consent:true,trial:{id:crypto.randomUUID()},parallel:1,signal});
    let mitigated=0;
    const pending=[];
    for(let i=0;i<24;i++){
      signal.throwIfAborted();
      pending.push(fetchOne(i).then(r=>{
        if(!signal.aborted&&r.event.peer&&r.control.mode==="assisted"){
          if(++mitigated===1)record("First verified WebRTC transfer");
          step(3,"Mitigation active · "+mitigated+" peer deliveries.");
          show("summary",fmt(totals[1])+" delivered by the sender during the burst.");
        }
      },err=>{if(!signal.aborted)ctrl.abort(err);}));
      await pause(250);
    }
    await Promise.all(pending);signal.throwIfAborted();
    if(!mitigated||hot?.mode!=="assisted")throw Error("No verified mitigation. Check peer connectivity.");
    await pause(1200);
    step(4,"Withdrawing the seed while demand is high.");
    seed.leave();
    await until(()=>hot?.holders===0);
    const recovered=await fetchOne(0);
    if(recovered.event.origin!==m.size||recovered.control.mode!=="assisted")throw Error("Fallback not observed");
    record("Seed offline · verified HTTP fallback");
    clean();await pause(1200);
    step(5,"Burst stopped. Waiting for the 10 s window and 15 s cooldown.");
    await until(()=>hot?.mode==="normal",40000);
    if(quiet?.mode!=="normal")throw Error("Quiet resource changed mode.");
    step(6,"Recovered · no manual reset required.");
    show("summary",mitigated+" peer deliveries · "+fmt(totals[1])+" of origin traffic avoided during the burst.");
    record("All six stages passed");
    el("go").dataset.result="pass";
  }catch(err){
    ctrl.abort();
    const why=err.name==="AbortError"?"Demo stopped":err.message;
    show("summary",why);record(why);show("detail",why);el("go").dataset.result="failed";
  }finally{
    clean();active=null;el("stop").disabled=true;show("go","Run again");
  }
};
poll();
