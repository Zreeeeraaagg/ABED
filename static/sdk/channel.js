import {chunkLength} from "./integrity.js";
const HEADER=14;
export function frame(seq,index,data){
  const buf=new ArrayBuffer(HEADER+data.byteLength);
  const view=new DataView(buf);
  view.setUint8(0,1); view.setUint8(1,1);
  view.setUint32(2,seq); view.setUint32(6,index); view.setUint32(10,data.byteLength);
  new Uint8Array(buf,HEADER).set(new Uint8Array(data));
  return buf;
}
export function parse(buf,m){
  if(!(buf instanceof ArrayBuffer)||buf.byteLength<HEADER||buf.byteLength>m.chunk_size+HEADER)
    throw Error("Frame size");
  const v=new DataView(buf),seq=v.getUint32(2),index=v.getUint32(6),n=v.getUint32(10);
  if(v.getUint8(0)!==1||v.getUint8(1)!==1||!seq||
     n!==buf.byteLength-HEADER||n!==chunkLength(m,index))throw Error("Frame header");
  return {seq,index,data:new Uint8Array(buf,HEADER)};
}
export function send(pc,ch,data){
  const max=pc.sctp?.maxMessageSize;
  if(ch.readyState!=="open" || (max && (data.byteLength??data.length)>max))
    throw Error("Channel unavailable");
  ch.send(data);
}

// Only bounded indexed requests are queued. A single pump owns the sender buffer.
export function serveChannel(net,pc,ch,offer){
  const m=net.manifest;
  const close=()=>net.close(pc);
  if(ch.label!=="abed.v1"||!ch.ordered||ch.maxRetransmits!==null||ch.maxPacketLifeTime!==null)return close();
  const queue=[];
  let running=false,last=0;
  ch.bufferedAmountLowThreshold=32768;
  ch.onclose=ch.onerror=close;
  async function pump(){
    if(running)return;
    running=true;
    try {
      while(queue.length && ch.bufferedAmount<131072){
        const {seq,index}=queue.shift();
        const file=net.getFile();
        const start=index*m.chunk_size;
        const data=await file.slice(start,start+chunkLength(m,index)).arrayBuffer();
        if(file!==net.getFile()||!net.links.has(pc))throw Error("Withdrawn");
        send(pc,ch,frame(seq,index,data));
        net.progress(pc);
      }
    } catch {close();}
    finally {running=false;}
  }
  ch.onbufferedamountlow=pump;
  ch.onmessage=({data})=>{
    try {
      if(typeof data!=="string"||data.length>256||queue.length>=8)throw Error();
      const {seq,index,lease,version}=JSON.parse(data);
      if(lease===offer.lease_id && version===m.version && seq===0 && index===-1 && !last){
        send(pc,ch,"pong");return;
      }
      if(lease!==offer.lease_id || version!==m.version || seq!==last+1 || seq>4294967295)throw Error();
      chunkLength(m,index);
      last=seq;
      queue.push({seq,index});
      pump();
    } catch {close();}
  };
}
