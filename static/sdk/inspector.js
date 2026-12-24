export function inspect(d){
  const table=document.querySelector("#ranking");
  table.replaceChildren();
  function row(values,kind="td",selected=false){
    const tr=document.createElement("tr");
    if(selected)tr.className="selected";
    for(const v of values){const cell=document.createElement(kind);cell.textContent=v;tr.append(cell);}
    table.append(tr);
  }
  const chosen=d.rows.filter(r=>r.outcome);
  document.querySelector("#reason").textContent=d.reason+" · "+d.rank_ms.toFixed(2)+" ms · "+
    (chosen.length?chosen.map(r=>r.id.slice(0,6)+" / "+r.bytes+" B").join(" + "):"No eligible sender");
  row(["Rank","Peer","B","R","F","L","C","S","T","Before","After","Outcome"],"th");
  d.rows.forEach((r,i)=>row([i+1,r.id.slice(0,6),...r.x.map(x=>x.toFixed(2)),r.value.toFixed(3),
    r.updated?.toFixed(3)??"—",r.outcome??"standby"],"td",Boolean(r.outcome)));
  for(const r of d.excluded)row(["—",r.id?.slice(0,6),r.why]);
}
