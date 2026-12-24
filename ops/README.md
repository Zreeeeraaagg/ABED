# Release deployment

For the verified Windows demo use run.cmd on loopback or demo.py for the isolated, pinned TLS rehearsal. Neither command changes OS trust. Compose is an additional Linux amd64 deployment target. Only the gateway publishes a port. Keep the private back end isolated because the workers trust its proxy headers.

Provide an existing trusted TLS leaf and chain at fullchain.pem and key at privkey.pem in a dedicated directory outside the project readable by UID 10001. Use the DNS name on the certificate. The default published address is loopback. Choose the intended private LAN interface explicitly for a physical test. Keep the same strong credentials on redeployment. Do not print the resolved Compose environment.

~~~sh
export REDIS_PASSWORD="$(python3 -c 'import secrets;print(secrets.token_hex(32))')"
export ABED_SECRET="$(python3 -c 'import secrets;print(secrets.token_hex(32))')"
export ABED_TLS_DIR=/absolute/path/to/tls
docker compose config --quiet
docker compose up --build --wait
docker compose ps
~~~

Use a dedicated project network and trusted operators. Keep credentials in a deployment secret manager. The short-lived consent token provides session binding without authenticating a campus account. No third-party STUN or TURN service is configured. Validate a publicly trusted HTTPS hostname, WebRTC in both directions, peer withdrawal and HTTP recovery on each intended device. Roll back by choosing Origin · single GET in the resource lab. To stop without deleting volumes, run docker compose stop.

[Compose readiness](https://docs.docker.com/compose/how-tos/startup-order/) · [aiohttp WebSocket server](https://docs.aiohttp.org/en/stable/web_reference.html) · [aiohttp client](https://docs.aiohttp.org/en/stable/client_reference.html) · [Browser animation frames](https://developer.mozilla.org/en-US/docs/Web/API/Window/requestAnimationFrame)
