"""Single-run LYA deployment recovery. Invoked only by the staged Actions workflow."""
import json
import os
import re
import sys
import time
from http.client import HTTPSConnection

import oci
from oci.core import models


REGION = "ap-mumbai-1"
NAME = "lya-oracle-recovery"
SHAPE = "VM.Standard.A1.Flex"


class Stop(Exception):
    pass


def check(condition, reason):
    if not condition:
        raise Stop(reason)


def rows(method, *args, **kwargs):
    return oci.pagination.list_call_get_all_results(method, *args, **kwargs).data


def telegram(method, **params):
    token = os.environ["BOT_TOKEN"]
    owner = os.environ["OWNER_ID"]
    check(re.fullmatch(r"[1-9]\d{0,18}", owner) and re.fullmatch(r"[1-9]\d+:[\w-]{32,}", token),
          "Invalid alert configuration")
    conn = HTTPSConnection("api.telegram.org", timeout=15)
    try:
        body = json.dumps(dict(chat_id=owner, **params)).encode()
        conn.request("POST", f"/bot{token}/{method}", body, {"Content-Type": "application/json"})
        response = conn.getresponse()
        check(response.status == 200, "Telegram rejected request")
        data = json.loads(response.read(65536))
        check(data.get("ok") is True, "Telegram response unconfirmed")
        chat = data["result"] if method == "getChat" else data["result"]["chat"]
        check(chat["type"] == "private" and str(chat["id"]) == owner, "Wrong alert destination")
    finally:
        conn.close()


def notify(message):
    if not os.environ.get("BOT_TOKEN"):
        return
    telegram("sendMessage", text=message, allow_paid_broadcast=False, protect_content=True)


def clients():
    cfg = dict(region=REGION, tenancy=os.environ["TENANCY"], user=os.environ["RECOVERY_USER"],
               fingerprint=os.environ["FINGERPRINT"], key_content=os.environ["RECOVERY_KEY"])
    oci.config.validate_config(cfg)
    opts = dict(config=cfg, timeout=(8, 40), retry_strategy=oci.retry.NoneRetryStrategy())
    return (oci.identity.IdentityClient(**opts), oci.core.ComputeClient(**opts),
            oci.core.BlockstorageClient(**opts), oci.core.VirtualNetworkClient(**opts),
            oci.limits.LimitsClient(**opts), json.loads(os.environ["FREE_CHECK"]))


def preflight(env, services):
    iam, compute, volumes, network, limits, billing = services
    root = env["TENANCY"]
    regions = rows(iam.list_region_subscriptions, root)
    check(len(regions) == 1 and regions[0].region_name == REGION and regions[0].is_home_region
          and regions[0].status == "READY", "Unexpected region")
    check(not rows(iam.list_compartments, root, compartment_id_in_subtree=True,
                   access_level="ANY", lifecycle_state="ACTIVE"), "Compartment inventory changed")
    # The owner session checks the plan before handoff. The worker never receives billing access.
    check(billing["plan"] == "FREE_TIER" and billing["tenancy"] == root
          and billing["until"] == int(env["UNTIL"])
          and billing["checked"] <= time.time() < billing["until"] <= billing["checked"] + 86400,
          "Free Tier verification missing, expired or mismatched")
    domains = rows(iam.list_availability_domains, root)
    check(len(domains) == 1, "Domain inventory changed")
    ad = domains[0].name
    disks = rows(volumes.list_boot_volumes, compartment_id=root, availability_domain=ad)
    check(len(disks) == 1 and disks[0].id == env["BOOT_ID"] and disks[0].size_in_gbs == 200
          and disks[0].vpus_per_gb == 10 and disks[0].availability_domain == ad
          and disks[0].image_id == env["IMAGE_ID"] and disks[0].lifecycle_state == "AVAILABLE"
          and not rows(volumes.list_volumes, compartment_id=root), "Disk or storage changed")
    backups = rows(volumes.list_boot_volume_backups, root)
    check(len(backups) == 1 and backups[0].id == env["BACKUP_ID"]
          and backups[0].boot_volume_id == env["BOOT_ID"] and backups[0].lifecycle_state == "AVAILABLE"
          and not rows(volumes.list_volume_backups, root), "Backup changed")
    subnets = rows(network.list_subnets, root)
    check(len(subnets) == 1 and subnets[0].id == env["SUBNET_ID"]
          and subnets[0].availability_domain in (None, ad) and subnets[0].lifecycle_state == "AVAILABLE",
          "Subnet changed")
    check(all(a.lifecycle_state == "DETACHED" for a in rows(compute.list_boot_volume_attachments, ad, root)),
          "Disk in use")
    for resource, target in (("core", 2), ("memory", 12)):
        quota = limits.get_resource_availability("compute", f"standard-a1-{resource}-count",
                                                 root, availability_domain=ad).data
        check(quota.available == target and quota.used == 0, "A1 allowance changed")
    check(not rows(compute.list_instances, root), "Instance inventory changed")
    return models.LaunchInstanceDetails(
        compartment_id=root, availability_domain=ad, display_name=NAME, shape=SHAPE,
        shape_config=models.LaunchInstanceShapeConfigDetails(ocpus=2, memory_in_gbs=12),
        source_details=models.InstanceSourceViaBootVolumeDetails(boot_volume_id=env["BOOT_ID"]),
        create_vnic_details=models.CreateVnicDetails(subnet_id=env["SUBNET_ID"], assign_public_ip=False),
        capacity_reservation_id="")


def launch(compute, request, run_id):
    try:
        vm = compute.launch_instance(request, opc_retry_token="lya-" + run_id,
                                     retry_strategy=oci.retry.NoneRetryStrategy()).data
    except oci.exceptions.ServiceError as error:
        if (error.status == 500 and error.code == "InternalError"
                and re.match(r"out of (?:host )?capacity\b", error.message.strip(), re.I)):
            return "capacity"
        raise
    check(vm.id and vm.id.startswith("ocid1.instance."), "Launch outcome unclear")
    for attempt in range(30):
        if attempt:
            time.sleep(10)
        current = compute.get_instance(vm.id).data
        check(current.id == vm.id and current.display_name == NAME and current.shape == SHAPE
              and current.shape_config.ocpus == 2 and current.shape_config.memory_in_gbs == 12,
              "Unexpected instance response")
        if current.lifecycle_state == "RUNNING":
            attachments = rows(compute.list_boot_volume_attachments, request.availability_domain,
                               request.compartment_id, instance_id=vm.id)
            check(any(a.instance_id == vm.id and a.boot_volume_id == request.source_details.boot_volume_id
                      and a.lifecycle_state == "ATTACHED" for a in attachments), "Disk attachment unverified")
            return "running"
        check(current.lifecycle_state in ("PROVISIONING", "STARTING"), "VM startup stopped")
    return "pending"


def guard(env, now):
    check(env["GITHUB_REPOSITORY"] == "Kathirvel2321/lya2.0" and env["GITHUB_REF"] == "refs/heads/main"
          and env["GITHUB_RUN_ATTEMPT"] == "1" and env["PUBLIC"] == "true", "Unexpected run context")
    check(env["GITHUB_EVENT_NAME"] in ("workflow_dispatch", "schedule"), "Invalid event")
    check(0 < int(env["UNTIL"]) - now <= 86400, "Recovery window closed or too long")
    if env["GITHUB_EVENT_NAME"] == "schedule" or env.get("START") == "true":
        check(re.fullmatch("[0-9a-f]{40}", env["GITHUB_SHA"]) and env["ARMED_SHA"] == env["GITHUB_SHA"],
              "Unapproved revision")


def main():
    env = os.environ
    verified = False
    try:
        guard(env, time.time())
        if env.get("BOT_TOKEN"):
            telegram("getChat")
            verified = True
        services = clients()
        request = preflight(env, services)
        if env["GITHUB_EVENT_NAME"] == "workflow_dispatch" and env.get("START") != "true":
            notify("LYA recovery test passed. No instance was requested.")
            print("Read-only checks passed.")
            return 0
        guard(env, time.time())
        for cycle in range(64):
            started = time.monotonic()
            if cycle:
                request = preflight(env, services)
            guard(env, time.time())
            outcome = launch(services[1], request, env["GITHUB_RUN_ID"] + "-" + str(cycle))
            if outcome != "capacity":
                break
            print("Capacity unavailable. Waiting five minutes.", flush=True)
            if time.time() + 300 >= int(env["UNTIL"]):
                print("Recovery window ending.")
                return 0
            time.sleep(max(0, 300 - (time.monotonic() - started)))
        if outcome == "capacity":
            print("Capacity unavailable.")
            with open(env["GITHUB_OUTPUT"], "a", encoding="utf-8") as result:
                result.write("retry=true\n")
            return 0
        if outcome == "running":
            print("VM running. Original disk attached.")
            notify("Oracle confirms the LYA VM is running with the original disk. LYA service health is unverified.")
            return 0
        raise Stop("Launch accepted, startup still unconfirmed")
    except Exception as exc:
        if isinstance(exc, oci.exceptions.ServiceError):
            print("Oracle check", exc.operation_name, exc.status, exc.code)
        # Never print provider bodies, private identifiers, credentials or URLs.
        print(str(exc) if isinstance(exc, Stop) else "Recovery check failed. Inspect Compute before restarting.")
        if verified:
            try:
                notify("LYA recovery needs attention. Check Oracle Compute and GitHub Actions before restarting.")
            except Exception:
                print("Alert delivery unconfirmed.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
