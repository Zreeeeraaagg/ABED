-- All keys live on one lab Redis primary. Session IDs never get reassigned.
local p=KEYS[1]
local op,id,worker,version,peer,epoch,lease,action=unpack(ARGV)
local tm=redis.call('TIME')
local t=tonumber(tm[1])*1000+math.floor(tonumber(tm[2])/1000)
local call=redis.call
local sessions=p..'live'
local function owner(i) return call('GET',p..'owner:'..i) end
local function have(i) return call('GET',p..'have:'..i) end
local function slots(i)
 local k=p..'slots:'..i
 call('ZREMRANGEBYSCORE',k,'-inf',t)
 return k
end
local function drop(i)
 call('DEL',p..'have:'..i,p..'slots:'..i)
end
call('ZREMRANGEBYSCORE',sessions,'-inf',t)
if op=='join' then
 if call('ZCARD',sessions)>=32 or not call('SET',p..'used:'..id,1,'NX','EX',125) then return 0 end
 call('SET',p..'owner:'..id,worker..':'..epoch,'PX',15000)
 call('ZADD',sessions,t+15000,id)
 return 1
end
if op=='stats' or op=='find' then
 local out={}
 local n=0
 if op=='find' then
  if not owner(id) then return -1 end
  local k=p..'rate:'..id
  call('ZREMRANGEBYSCORE',k,'-inf',t-1000)
  if call('ZCARD',k)>=10 then return -2 end
  call('ZADD',k,t,lease)
  call('PEXPIRE',k,1000)
 end
 local used=0
 for _,i in ipairs(call('ZRANGE',sessions,0,-1)) do
  local v=have(i)
  local o=owner(i)
  if v and o and (version=='' or v==version) then
   n=n+1
   local busy=call('ZCARD',slots(i))
   used=used+busy
   if i~=id and busy<4 and #out<16 then table.insert(out,{i,string.match(o,':(.+)$'),4-busy,15000-call('PTTL',p..'owner:'..i)}) end
  end
 end
 if op=='stats' then return {call('ZCARD',sessions),n,used} end
 return out
end
local o=owner(id)
if not o or (worker~='' and o~=worker) then return 0 end
if op=='leave' then
 drop(id)
 call('DEL',p..'owner:'..id)
 call('ZREM',sessions,id)
 return 1
elseif op=='withdraw' then drop(id) return 1
elseif op=='beat' or op=='have' then
 call('PEXPIRE',p..'owner:'..id,15000)
 call('ZADD',sessions,t+15000,id)
 if op=='have' then
  if have(id)~=version then drop(id) end
  call('SET',p..'have:'..id,version,'PX',15000)
 else call('PEXPIRE',p..'have:'..id,15000) end
 return 1
end
local dest=owner(peer)
if id==peer or not dest or string.match(dest,':(.+)$')~=epoch or have(peer)~=version then return 0 end
local k=slots(peer)
local alive=call('ZSCORE',k,lease)
if op=='reserve' then
 if not alive and call('ZCARD',k)>=4 then return 0 end
elseif op=='renew' then
 if not alive then return 0 end
elseif op=='release' then
 call('ZREM',k,lease)
 return 1
elseif op=='route' then
 if not alive then return 0 end
 local target=dest
 if action=='back' then target=o end
 return string.match(target,'^([^:]+)')
else return 0 end
call('ZADD',k,t+8000,lease)
call('PEXPIRE',k,9000)
return 1


