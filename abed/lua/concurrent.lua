-- One sorted-set entry per open download. Redis time is common to both workers.
local tm = redis.call('TIME')
local now = tonumber(tm[1])*1000 + math.floor(tonumber(tm[2])/1000)
local active, state, setting = KEYS[1], KEYS[2], KEYS[3]
local op, member = ARGV[1], ARGV[2]
local high = tonumber(redis.call('GET', setting) or '8')
local low = math.min(3, math.floor(high/2))
redis.call('ZREMRANGEBYSCORE', active, '-inf', now)
if op == 'open' then
    redis.call('ZADD',active,'NX',now+tonumber(ARGV[3]),member)
    redis.call('PEXPIRE',active,90000)
elseif op == 'close' then
    redis.call('ZREM',active,member)
end
local n = redis.call('ZCARD',active)
local mode = redis.call('HGET',state,'mode') or 'normal'
local epoch = tonumber(redis.call('HGET',state,'epoch') or '0')
local below = tonumber(redis.call('HGET',state,'below') or '-1')
if op == 'reset' and n == 0 then
    mode, below, epoch = 'normal', -1, 0
elseif mode == 'normal' and n > high then
    mode, below, epoch = 'assisted', -1, epoch+1
elseif mode == 'assisted' and n <= low then
    if below < 0 then below=now end
    if now-below >= 15000 then mode, below, epoch = 'normal', -1, epoch+1 end
else
    below = -1
end
redis.call('HSET',state,'mode',mode,'epoch',epoch,'below',below)
redis.call('PEXPIRE',state,120000)
return {n,mode,epoch,now,below,high,low}
