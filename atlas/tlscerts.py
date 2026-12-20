"""HTTPS for your phone without the warning (idea 42).

Atlas makes its own small certificate authority on this computer, once, and signs a certificate for this computer's
addresses on your home network (and on Tailscale, for use away from home). You install the authority's certificate on
your phone once; from then on the phone trusts Atlas, with no warning.

The authority is name-constrained: it can only vouch for private network addresses (10.x, 172.16-31.x, 192.168.x,
Tailscale's 100.64-127.x), names ending in .local or .ts.net, and localhost. Even if its key were stolen, it could
not vouch for a real website. The key never leaves Atlas's folder and is stored readable by you only.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import ipaddress
import socket
from pathlib import Path
from typing import Any

from .config import write_private

PRIVATE_NETS = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10",
                                                   "127.0.0.0/8")]
TAILSCALE = ipaddress.ip_network("100.64.0.0/10")
DAYS = 397  # phones refuse server certificates valid for much longer


def local_addresses() -> list[dict[str, str]]:
    """This computer's addresses that a phone can reach: home network and Tailscale (never public addresses)."""
    import psutil

    out = []
    for nic, addrs in psutil.net_if_addrs().items():
        for a in addrs:
            if a.family != socket.AF_INET:
                continue
            ip = ipaddress.ip_address(a.address)
            if ip.is_loopback or not any(ip in n for n in PRIVATE_NETS):
                continue
            out.append({"ip": str(ip), "nic": nic, "kind": "tailscale" if ip in TAILSCALE else "home network"})
    return out


def _names() -> list[str]:
    host = socket.gethostname().split(".")[0].lower()
    return [f"{host}.local", "localhost"] if host else ["localhost"]


def _ca(folder: Path):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    key_p, cert_p = folder / "ca-key.pem", folder / "ca.crt"
    if key_p.exists() and cert_p.exists():
        key = serialization.load_pem_private_key(key_p.read_bytes(), password=None)
        cert = x509.load_pem_x509_certificate(cert_p.read_bytes())
        if cert.not_valid_after_utc > dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=60):
            return key, cert
    folder.mkdir(parents=True, exist_ok=True)
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"Atlas on {socket.gethostname()[:40]} (local only)"),
                      x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Atlas personal assistant")])
    now = dt.datetime.now(dt.timezone.utc)
    permitted = ([x509.IPAddress(n) for n in PRIVATE_NETS]
                 + [x509.DNSName("local"), x509.DNSName("ts.net"), x509.DNSName("localhost")])
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - dt.timedelta(minutes=5))
            .not_valid_after(now + dt.timedelta(days=3650))
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .add_extension(x509.KeyUsage(digital_signature=True, key_cert_sign=True, crl_sign=True,
                                         content_commitment=False, key_encipherment=False, data_encipherment=False,
                                         key_agreement=False, encipher_only=False, decipher_only=False), critical=True)
            .add_extension(x509.NameConstraints(permitted_subtrees=permitted, excluded_subtrees=None), critical=True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
            .sign(key, hashes.SHA256()))
    write_private(key_p, key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()).decode())
    cert_p.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    (folder / "server.crt").unlink(missing_ok=True)  # signed by the old authority: make a new one
    return key, cert


def ensure(folder: Path, ips: list[str] | None = None) -> dict[str, Any]:
    """The authority and a server certificate covering this computer's current addresses (made again when the
    addresses change or it is near its end)."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

    ca_key, ca = _ca(folder)
    ips = sorted(set(ips if ips is not None else [a["ip"] for a in local_addresses()]) | {"127.0.0.1"})
    names = _names()
    crt_p, key_p = folder / "server.crt", folder / "server-key.pem"
    if crt_p.exists() and key_p.exists():
        cur = x509.load_pem_x509_certificate(crt_p.read_bytes())
        san = cur.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        have = sorted(str(i) for i in san.get_values_for_type(x509.IPAddress))
        fresh = cur.not_valid_after_utc > dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=30)
        if have == ips and sorted(san.get_values_for_type(x509.DNSName)) == sorted(names) and fresh:
            return info(folder)
    key = ec.generate_private_key(ec.SECP256R1())
    now = dt.datetime.now(dt.timezone.utc)
    cert = (x509.CertificateBuilder()
            .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, names[0])]))
            .issuer_name(ca.subject).public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - dt.timedelta(minutes=5)).not_valid_after(now + dt.timedelta(days=DAYS))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName(n) for n in names]
                                                       + [x509.IPAddress(ipaddress.ip_address(i)) for i in ips]),
                           critical=False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
            .sign(ca_key, hashes.SHA256()))
    write_private(key_p, key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()).decode())
    crt_p.write_bytes(cert.public_bytes(serialization.Encoding.PEM) + ca.public_bytes(serialization.Encoding.PEM))
    return info(folder)


def info(folder: Path) -> dict[str, Any]:
    from cryptography import x509
    from cryptography.hazmat.primitives import serialization

    ca = x509.load_pem_x509_certificate((folder / "ca.crt").read_bytes())
    der = ca.public_bytes(serialization.Encoding.DER)
    fp = hashlib.sha256(der).hexdigest().upper()
    return {"ca": str(folder / "ca.crt"), "cert": str(folder / "server.crt"), "key": str(folder / "server-key.pem"),
            "fingerprint": ":".join(fp[i:i + 2] for i in range(0, len(fp), 2)),
            "ca_until": ca.not_valid_after_utc.date().isoformat()}
