import {Delivery} from "./sdk/client.js";
import {PeerNetwork} from "./peers.js";
import {inspect} from "./sdk/inspector.js";
const el=id=>document.getElementById(id);
const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms));
let controller;
el("stop").onclick=()=>controller?.abort();
addEventListener("pagehide",()=>controller?.abort());
el("run").onclick=async()=>{
  if(controller)return;
  const ctrl=controller=new AbortController();
  const peers=[],receiver=new Delivery(),signal=ctrl.signal;
  const delay=[1,8];
  el("run").dataset.result="running";
  el("run").disabled=el("policy").disabled=true;
  el("stop").disabled=false;
  const cleanup=()=>{receiver.leave();for(const p of peers)p.leave();};
  signal.addEventListener("abort",cleanup,{once:true});
  const show=text=>el("detail").textContent=text;
  for(const id of ["events","ranking","waves","reason"])el(id).replaceChildren();
  el("wins").textContent="0 / 0";el("payload").textContent="0 KiB";
  let wins=0,bytes=0,peak=0;
  const durations=[];
  try{
    show("Verifying the 256 KiB notice…");
    for(let i=0;i<2;i++){
      const {manifest,blob}=await new Delivery().load("notice",{policy:"whole",signal});
      const source={slice(a,b){return {async arrayBuffer(){
        await pause(delay[i]);
        return blob.slice(a,b).arrayBuffer();
      }};}};
      const peer=new PeerNetwork(manifest,()=>source,()=>{});
      peers.push(peer);
      await peer.join();
      signal.throwIfAborted();
      if(i===1)await receiver.join(manifest);
    }
    const identify=id=>peers.findIndex(p=>p.self===id);
    receiver.onRanking=d=>inspect({...d,rows:d.rows.map(r=>({...r,id:["A","B"][identify(r.id)]??"Other"}))});
    for(let wave=1;wave<=12;wave++){
      signal.throwIfAborted();
      if(wave===7)delay.reverse();
      const fast=delay.indexOf(1);
      show("Wave "+wave+" / 12 · "+(fast?"B":"A")+" has the lower delay");
      const result=await receiver.load("notice",{signal,consent:true,manual:true,parallel:1,
        selector:el("policy").value,trial:{id:crypto.randomUUID()}});
      const i=identify(result.attempts[0]?.peer);
      const label=i<0?"HTTP or other":["A","B"][i];
      const success=i===fast && result.event.peer===result.manifest.size;
      if(success)wins++;
      bytes+=result.event.peer;
      const ms=Math.round(result.event.elapsed_ms);
      const li=document.createElement("li");
      li.textContent="Wave "+wave+" · "+label+" · "+ms+" ms · "+result.source;
      el("events").prepend(li);
      if(el("events").children.length>5)el("events").lastChild.remove();
      el("wins").textContent=wins+" / "+wave;
      el("payload").textContent=Math.round(bytes/1024)+" KiB";
      const bar=document.createElement("div");
      bar.className=success?"":"slow";bar.textContent=i<0?"–":label;bar.title=li.textContent;
      durations.push(ms);peak=Math.max(peak,ms);
      el("waves").append(bar);
      [...el("waves").children].forEach((b,k)=>b.style.height=(180*durations[k]/peak)+"px");
      await pause(320);
    }
    signal.throwIfAborted();
    show("Complete · both temporary senders withdrawn");
    el("run").dataset.result="complete";
  }catch(err){
    show(signal.aborted?"Stopped":err.message);el("run").dataset.result="stopped";
  }finally{
    cleanup();controller=null;el("run").disabled=el("policy").disabled=false;
    el("stop").disabled=true;el("run").textContent="Run again";
  }
};
