"""Controlla da AWS che la macchina del pilota sia chiusa e cifrata (SEC-19, SEC-20, SEC-23).

    python3 ops/aws_check.py --region <regione> --instance i-... --bucket <bucket dei backup>

Solo letture. Gira in AWS CloudShell senza installare niente (serve la CLI `aws`),
con un utente che puo' leggere EC2, SSM e S3. Esce con 1 se un controllo non passa:
l'output e' la prova da allegare alla checklist. Runbook: ops/aws.md.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections.abc import Callable
from typing import Any

Aws = Callable[..., Any]
Check = tuple[str, bool, str]

#: Una configurazione mai impostata: per AWS e' un errore, per noi un "no".
_ABSENT = ("NoSuchPublicAccessBlockConfiguration", "NoSuchLifecycleConfiguration")


def aws(region: str) -> Aws:
    def call(*args: str) -> Any:
        done = subprocess.run(
            ["aws", "--region", region, "--output", "json", *args], capture_output=True, text=True, check=False
        )
        if done.returncode:
            if any(name in done.stderr for name in _ABSENT):
                return {}
            # Un permesso mancante non e' un controllo fallito: non si sa, e si dice.
            raise SystemExit(f"aws {' '.join(args[:2])}: {done.stderr.strip()}")
        return json.loads(done.stdout or "{}")

    return call


def instance_checks(call: Aws, instance_id: str) -> list[Check]:
    found = call("ec2", "describe-instances", "--instance-ids", instance_id)
    instance = found["Reservations"][0]["Instances"][0]
    # Un'istanza puo' avere piu' schede di rete, ognuna con i suoi gruppi.
    groups = {g["GroupId"] for card in instance["NetworkInterfaces"] for g in card["Groups"]}
    rules = [
        f"{group['GroupId']} porta {rule.get('FromPort', 'tutte')}"
        for group in call("ec2", "describe-security-groups", "--group-ids", *sorted(groups))["SecurityGroups"]
        for rule in group["IpPermissions"]
    ]
    metadata = instance["MetadataOptions"]
    volumes = [disk["Ebs"]["VolumeId"] for disk in instance["BlockDeviceMappings"] if "Ebs" in disk]
    plain = [
        volume["VolumeId"]
        for volume in call("ec2", "describe-volumes", "--volume-ids", *volumes)["Volumes"]
        if not volume["Encrypted"]
    ]
    managed = call(
        "ssm", "describe-instance-information", "--filters", f"Key=InstanceIds,Values={instance_id}"
    )["InstanceInformationList"]
    return [
        ("Nessuna porta aperta in ingresso", not rules, ", ".join(rules) or "0 regole"),
        (
            "Credenziali della macchina fuori dalla portata dei container",
            metadata["HttpTokens"] == "required" and metadata["HttpPutResponseHopLimit"] == 1,
            f"IMDSv2 {metadata['HttpTokens']}, hop limit {metadata['HttpPutResponseHopLimit']}",
        ),
        ("Dischi cifrati", bool(volumes) and not plain, ", ".join(plain) or f"{len(volumes)} su {len(volumes)}"),
        (
            "Accesso con Session Manager, senza SSH",
            any(item["PingStatus"] == "Online" for item in managed),
            managed[0]["PingStatus"] if managed else "non registrata",
        ),
    ]


def account_checks(call: Aws) -> list[Check]:
    default = call("ec2", "get-ebs-encryption-by-default")["EbsEncryptionByDefault"]
    return [("Ogni disco nuovo nasce cifrato", default, "attivo" if default else "spento")]


def bucket_checks(call: Aws, bucket: str) -> list[Check]:
    block = call("s3api", "get-public-access-block", "--bucket", bucket).get("PublicAccessBlockConfiguration", {})
    versioning = call("s3api", "get-bucket-versioning", "--bucket", bucket).get("Status", "spento")
    rules = call("s3api", "get-bucket-lifecycle-configuration", "--bucket", bucket).get("Rules", [])
    expiry = [
        rule for rule in rules
        if rule["Status"] == "Enabled" and "Days" in rule.get("Expiration", {})
        and "NoncurrentVersionExpiration" in rule
    ]
    return [
        ("Bucket dei backup mai pubblico", len(block) == 4 and all(block.values()), f"{sum(block.values())} blocchi su 4"),
        ("Un backup sovrascritto si recupera", versioning == "Enabled", f"versioni: {versioning}"),
        ("I backup vecchi scadono da soli", bool(expiry), f"{len(expiry)} regole valide"),
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    for name in ("region", "instance", "bucket"):
        parser.add_argument(f"--{name}", required=True)
    args = parser.parse_args()
    call = aws(args.region)
    checks = [*instance_checks(call, args.instance), *account_checks(call), *bucket_checks(call, args.bucket)]
    for title, passed, detail in checks:
        print(f"{'PASS' if passed else 'FAIL'}  {title} ({detail})")
    return 0 if all(passed for _, passed, _ in checks) else 1


if __name__ == "__main__":
    sys.exit(main())
