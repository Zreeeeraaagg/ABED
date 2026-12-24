local tm = redis.call('TIME')
local now = tonumber(tm[1])*1000 + math.floor(tonumber(tm[2])/1000)
if ARGV[6] then now=tonumber(ARGV[6]) end
local window, high, low, hold = tonumber(ARGV[1]), tonumber(ARGV[2]), tonumber(ARGV[3]), tonumber(ARGV[4])
local member = ARGV[5]
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now-window)
if member ~= '' and redis.call('SET', KEYS[3], '1', 'NX', 'PX', 120000) then
  redis.call('ZADD', KEYS[1], now, member)
end
local n = redis.call('ZCARD', KEYS[1])
local state = redis.call('HGET', KEYS[2], 'state') or 'normal'
local below = tonumber(redis.call('HGET', KEYS[2], 'below') or '-1')
local epoch = tonumber(redis.call('HGET', KEYS[2], 'epoch') or '0')
if state == 'normal' and n >= high then
  state, below, epoch = 'assisted', -1, epoch+1
elseif state == 'assisted' and n <= low then
  if below == -1 then below = now end
  if now-below >= hold then state, below, epoch = 'normal', -1, epoch+1 end
else
  below = -1
end
redis.call('HSET', KEYS[2], 'state', state, 'below', below, 'epoch', epoch)
redis.call('PEXPIRE', KEYS[1], 120000)
redis.call('PEXPIRE', KEYS[2], 120000)
return {n, state, epoch, now, below}
