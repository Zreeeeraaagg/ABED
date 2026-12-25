"""Run the two-device demo on the Windows host's chosen private Wi-Fi address."""

import argparse
from datetime import datetime, timedelta, timezone
from ipaddress import IPv4Address
from pathlib import Path

import trustme
import asyncio
import os
from ops.campus import main
from cryptography import x509
from cryptography.hazmat.primitives import serialization

parser = argparse.ArgumentParser()
parser.add_argument("address", type=IPv4Address, help="PC Wi-Fi IPv4 address")
args = parser.parse_args()
if (
    not args.address.is_private
    or args.address.is_unspecified
    or args.address.is_multicast
):
    parser.error("Use the PC's private Wi-Fi address.")
folder = Path(__file__).resolve().parent / ".local" / str(args.address)
folder.mkdir(parents=True, exist_ok=True)
root, cert, key = (
    folder / name for name in ("ABED-demo-root.cer", "server.pem", "server.key")
)
if not (root.exists() and cert.exists() and key.exists()):
    ca = trustme.CA(path_length=0, organization_name="ABED local demo")
    leaf = ca.issue_cert(
        str(args.address), not_after=datetime.now(timezone.utc) + timedelta(days=30)
    )
    root.write_bytes(
        x509.load_pem_x509_certificate(ca.cert_pem.bytes()).public_bytes(
            serialization.Encoding.DER
        )
    )
    leaf.cert_chain_pems[0].write_to_path(str(cert))
    leaf.private_key_pem.write_to_path(str(key))
print(
    f"Demo URL: https://{args.address}:8443\nPublic certificate for the two devices: {root}",
    flush=True,
)
os.environ.update(
    ABED_LAN_IP=str(args.address),
    ABED_LAN_PORT="8443",
    ABED_CERT=str(cert),
    ABED_KEY=str(key),
)
try:
    asyncio.run(
        main(argparse.Namespace(portal_port=8036, dashboard_port=8037, open=True)),
        loop_factory=asyncio.SelectorEventLoop,
    )
except KeyboardInterrupt:
    pass
