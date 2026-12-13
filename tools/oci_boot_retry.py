"""Retry an OCI Ampere A1 launch from a preserved LYA boot volume."""

import argparse
import json
import re
import shutil
import subprocess
import sys
import time


RETRY_SECONDS = 300
SHAPE = "VM.Standard.A1.Flex"


def parser():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--region", required=True, help="OCI tenancy home region")
    cli.add_argument("--profile", default="DEFAULT", help="Local OCI CLI profile")
    cli.add_argument("--compartment-id", required=True)
    cli.add_argument("--subnet-id", required=True, help="Existing OCI subnet")
    cli.add_argument("--boot-volume-id", required=True, help="Existing OCI boot volume")
    cli.add_argument("--ocpus", type=int, choices=(1, 2), default=1, help="1 or 2 OCPUs, with 6 GB per OCPU")
    cli.add_argument("--attempts", type=int, default=12, help="Maximum launch requests, five minutes apart")
    cli.add_argument("--public-ip", action="store_true", help="Assign an ephemeral public IPv4 address")
    cli.add_argument("--launch", action="store_true", help="Send launch requests after verifying your remaining Always Free allowance")
    return cli


def invoke(oci, *arguments):
    return subprocess.run(
        [*oci, *arguments], stdin=subprocess.DEVNULL, capture_output=True,
        text=True, encoding="utf-8", errors="replace", timeout=120,
    )


def response_data(result, expected_type):
    if result.returncode == 0:
        try:
            data = json.loads(result.stdout)["data"]
        except (ValueError, KeyError, TypeError):
            return None
        if isinstance(data, expected_type):
            return data
    return None


def service_error(stderr):
    _, _, payload = stderr.partition("ServiceError:")
    try:
        error, _ = json.JSONDecoder().raw_decode(payload.lstrip())
    except ValueError:
        return {}
    return error if isinstance(error, dict) else {}


def run(args, oci):
    regions = response_data(invoke(oci, "iam", "region-subscription", "list", "--all"), list)
    if not regions or not any(
        isinstance(region, dict) and region.get("region-name") == args.region
        and region.get("is-home-region") is True and region.get("status") == "READY"
        for region in regions
    ):
        raise RuntimeError("Could not verify the selected region as the OCI tenancy home region.")

    volume = response_data(invoke(oci, "bv", "boot-volume", "get", "--boot-volume-id", args.boot_volume_id), dict)
    if not volume or volume.get("id") != args.boot_volume_id or volume.get("lifecycle-state") != "AVAILABLE":
        raise RuntimeError("Could not verify the existing boot volume in AVAILABLE state.")
    domain = volume.get("availability-domain")
    if not isinstance(domain, str) or not re.fullmatch(r"[\w:-]+", domain):
        raise RuntimeError("OCI did not return the boot volume's availability domain.")

    command = [
        "compute", "instance", "launch", "--display-name", "lya-oracle-recovery",
        "--compartment-id", args.compartment_id, "--subnet-id", args.subnet_id,
        "--availability-domain", domain, "--source-boot-volume-id", args.boot_volume_id,
        "--shape", SHAPE, "--shape-config", json.dumps({"ocpus": args.ocpus, "memoryInGBs": 6 * args.ocpus}),
        "--assign-public-ip", "true" if args.public_ip else "false",
        "--capacity-reservation-id", "",
    ]
    for attempt in range(1, args.attempts + 1):
        print(f"OCI launch attempt {attempt}/{args.attempts}", flush=True)
        result = invoke(oci, *command)
        if result.returncode == 0:
            instance = response_data(result, dict)
            if instance and str(instance.get("id", "")).startswith("ocid1.instance."):
                print("OCI accepted the launch. Check lya-oracle-recovery in Compute > Instances.")
                return 0
            raise RuntimeError("OCI reported success without an instance ID. Check Compute before retrying.")

        error = service_error(result.stderr)
        capacity = (
            error.get("status") == 500 and error.get("code") == "InternalError"
            and re.match(r"out of (?:host )?capacity\b", str(error.get("message", "")).strip(), re.I)
        )
        if not capacity:
            code = str(error.get("code", ""))
            label = f" ({code})" if re.fullmatch(r"[A-Za-z][A-Za-z0-9]{0,39}", code) else ""
            raise RuntimeError(f"OCI launch stopped{label}. Check Compute before retrying.")
        if attempt < args.attempts:
            print("Out of host capacity. Retrying in five minutes.", flush=True)
            time.sleep(RETRY_SECONDS)

    print("OCI returned out of host capacity on every attempt.", file=sys.stderr)
    return 2


def main(argv=None):
    cli = parser()
    args = cli.parse_args(argv)
    for value, pattern in (
        (args.region, r"[a-z][a-z0-9-]*-\d+"), (args.profile, r"[A-Za-z0-9_][A-Za-z0-9_.-]*"),
        (args.compartment_id, r"ocid1\.(?:compartment|tenancy)\.[A-Za-z0-9_.-]+"),
        (args.subnet_id, r"ocid1\.subnet\.[A-Za-z0-9_.-]+"),
        (args.boot_volume_id, r"ocid1\.bootvolume\.[A-Za-z0-9_.-]+"),
    ):
        if not re.fullmatch(pattern, value):
            cli.error("Invalid OCI region, profile or resource ID format.")
    if args.attempts < 1:
        cli.error("--attempts must be at least 1.")

    public_ip = "ephemeral public IPv4" if args.public_ip else "private IPv4"
    print(f"Plan: {SHAPE}, {args.ocpus} OCPU, {6 * args.ocpus} GB RAM, {public_ip}, "
          f"existing boot volume, up to {args.attempts} attempts.", flush=True)
    if not args.launch:
        print("Preview only. Use --launch after checking your remaining Always Free allowance.")
        return 0

    executable = shutil.which("oci")
    if not executable:
        print("The official OCI CLI is required on PATH for --launch.", file=sys.stderr)
        return 1
    try:
        return run(args, [executable, "--region", args.region, "--profile", args.profile,
                          "--no-retry", "--output", "json"])
    except RuntimeError as exc:
        print(exc, file=sys.stderr)
    except (OSError, subprocess.TimeoutExpired, KeyboardInterrupt):
        print("OCI command interrupted or unavailable. Check Compute before retrying.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
