"""Per-run local process stack. Child credentials and the test leaf stay in the temporary directory."""

from labstack import Lab, ROOT, port, wait
from pathlib import Path
import subprocess
import sys
import ssl
import hashlib
import base64
import json
from urllib.request import urlopen
from cryptography import x509
from cryptography.hazmat.primitives import serialization
import trustme


class Stack(Lab):
    def start(self, listen=None, rate=0, tls=True, trial=True):
        self.workers = [self.worker() for _ in range(2)]
        p = listen or port()
        self.root = Path(self.temp.name)
        self.meter = self.root / "gateway.jsonl"
        self.meter.touch()
        env = {
            **self.env,
            "ABED_WORKERS": ",".join(u for u, _ in self.workers),
            "ABED_PORT": str(p),
            "ABED_RATE": str(rate),
            "ABED_METER": str(self.meter),
            "ABED_LAB": str(int(trial)),
        }
        self.context = None
        self.args = [
            "--disable-background-timer-throttling",
            "--disable-renderer-backgrounding",
            "--disable-backgrounding-occluded-windows",
        ]
        if tls:
            ca = trustme.CA()
            leaf = ca.issue_cert("localhost", "127.0.0.1")
            env["ABED_CERT"] = str(self.root / "cert.pem")
            env["ABED_KEY"] = str(self.root / "key.pem")
            leaf.cert_chain_pems[0].write_to_path(env["ABED_CERT"])
            leaf.private_key_pem.write_to_path(env["ABED_KEY"])
            self.context = ssl.create_default_context()
            ca.configure_trust(self.context)
            key = x509.load_pem_x509_certificate(
                leaf.cert_chain_pems[0].bytes()
            ).public_key()
            digest = hashlib.sha256(
                key.public_bytes(
                    serialization.Encoding.DER,
                    serialization.PublicFormat.SubjectPublicKeyInfo,
                )
            ).digest()
            self.args.append(
                "--ignore-certificate-errors-spki-list="
                + base64.b64encode(digest).decode()
            )
        self.origin = ("https" if tls else "http") + "://127.0.0.1:" + str(p)
        self.proxy = subprocess.Popen(
            [sys.executable, "-m", "ops.gateway"], env=env, cwd=ROOT
        )
        self.children.append(self.proxy)
        wait(lambda: self.read()["ready"])
        assert self.proxy.poll() is None
        return self.origin

    def read(self, path="/api/metrics"):
        with urlopen(self.origin + path, context=self.context, timeout=2) as r:
            return json.load(r)

    def ledger(self):
        return [
            json.loads(line)
            for f in (self.root / "logs").glob("*.jsonl")
            for line in f.read_text().splitlines()
            if line.endswith("}")
        ]

    def charges(self):
        return [
            json.loads(line)
            for line in self.meter.read_text().splitlines()
            if line.endswith("}")
        ]


if __name__ == "__main__":
    with Stack() as stack:
        url = stack.start(8036, tls=False, trial=False)
        print("ABED · Open", url, "· Ctrl+C to stop", flush=True)
        try:
            stack.proxy.wait()
        except KeyboardInterrupt:
            pass
