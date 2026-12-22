"""Il controllo della macchina AWS dice FAIL quando qualcosa e' aperto (SEC-19, 20, 23)."""

from __future__ import annotations

from typing import Any

from ops import aws_check


def _account(*, open_port: bool = False, encrypted: bool = True, hops: int = 1, bucket: bool = True):
    answers: dict[str, Any] = {
        "describe-instances": {"Reservations": [{"Instances": [{
            "NetworkInterfaces": [{"Groups": [{"GroupId": "sg-1"}]}, {"Groups": [{"GroupId": "sg-2"}]}],
            "MetadataOptions": {"HttpTokens": "required", "HttpPutResponseHopLimit": hops},
            "BlockDeviceMappings": [{"Ebs": {"VolumeId": "vol-1"}}],
        }]}]},
        "describe-security-groups": {"SecurityGroups": [
            {"GroupId": "sg-1", "IpPermissions": []},
            {"GroupId": "sg-2", "IpPermissions": [{"FromPort": 5432}] if open_port else []},
        ]},
        "describe-volumes": {"Volumes": [{"VolumeId": "vol-1", "Encrypted": encrypted}]},
        "describe-instance-information": {"InstanceInformationList": [{"PingStatus": "Online"}]},
        "get-ebs-encryption-by-default": {"EbsEncryptionByDefault": True},
        "get-public-access-block": {"PublicAccessBlockConfiguration": dict.fromkeys("abcd", True)} if bucket else {},
        "get-bucket-versioning": {"Status": "Enabled"} if bucket else {},
        "get-bucket-lifecycle-configuration": {"Rules": [{
            "Status": "Enabled", "Expiration": {"Days": 35}, "NoncurrentVersionExpiration": {"NoncurrentDays": 7},
        }]} if bucket else {},
    }
    return lambda _service, operation, *_args: answers[operation]


def _failed(call) -> list[str]:
    checks = [
        *aws_check.instance_checks(call, "i-1"), *aws_check.account_checks(call),
        *aws_check.bucket_checks(call, "backup"),
    ]
    return [title for title, passed, _ in checks if not passed]


def test_a_closed_and_encrypted_machine_passes():
    assert _failed(_account()) == []


def test_each_hole_is_named():
    assert _failed(_account(open_port=True)) == ["Nessuna porta aperta in ingresso"]
    assert _failed(_account(encrypted=False)) == ["Dischi cifrati"]
    assert _failed(_account(hops=2)) == ["Credenziali della macchina fuori dalla portata dei container"]
    assert _failed(_account(bucket=False)) == [
        "Bucket dei backup mai pubblico", "Un backup sovrascritto si recupera", "I backup vecchi scadono da soli",
    ]
