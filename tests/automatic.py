from workers import Lab, get, client, load, sync_playwright, wait

with Lab() as lab, sync_playwright() as w:
    url, _ = lab.worker()
    b = w.chromium.launch()
    seed = client(b, url)
    load(seed, "Origin")
    wait(lambda: get(url)["holders"] == 1)
    for _ in range(6):
        load(seed, "Local cache")
    wait(lambda: get(url, "/v1/status/timetable")["window_count"] == 7)
    p = client(b, url)
    p.select_option("#policy", "auto")
    load(p, "Peer")
    assert get(url, "/v1/status/timetable")["mode"] == "assisted"
    assert get(url, "/v1/status/notice")["mode"] == "normal"
    q = client(b, url)
    q.select_option("#policy", "auto")
    q.evaluate("""() => {
 const real=window.fetch;
 window.fetch=async (url,opts)=>{
   if(url!=="/v1/loads")return real(url,opts);
   const result=await real(url,{...opts,signal:undefined});
   await new Promise(r=>setTimeout(r,350));
   opts.signal.throwIfAborted();
   return result;
 };
 }""")
    old = get(url)["origin_requests"]
    load(q, "Origin")
    q.wait_for_timeout(450)
    assert get(url)["origin_requests"] == old + 1 and get(url)["busy"] == 0
    print(
        "Seven observations including six hits. Eighth load via peer. Quiet notice normal. Late control ignored."
    )
    b.close()
