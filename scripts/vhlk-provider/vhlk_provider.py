#!/usr/bin/env python3
"""
vhlk-provider: keep ready-to-use VHLK disks on an XCP-ng SR.

Runs INSIDE a Debian VM on the XCP-ng pool. For each configured VHLK source:

  1. HEAD the URL; if size/ETag/Last-Modified are unchanged since last time, stop.
  2. Create a temporary scratch VDI through XAPI, attach it to THIS VM,
     format and mount it.
  3. Download the VHDX onto the scratch disk and hash it (SHA-256).
     If the hash is one we already provided, record it and stop.
  4. Create the target VDI on the target SR (size = the VHDX's virtual size),
     attach it to this VM and convert straight onto it with qemu-img.
     The data lands on the SR through this VM's own disk path: no second upload.
  5. Detach the target VDI, label it, record everything, destroy the scratch VDI.

Requirements (Debian): qemu-utils, curl, e2fsprogs, python3, and the XenAPI
package (`pip install XenAPI`, in a venv). Must run as root (mkfs, mount,
writing to /dev/xvdX).

Usage:
  vhlk_provider.py --config /etc/vhlk-provider/config.json            # check all sources
  vhlk_provider.py --config ... --source hlk-24h2 --force             # rebuild one
  vhlk_provider.py --config ... --dry-run                             # only report changes
"""

import argparse
import hashlib
import json
import logging
import subprocess
import sys
import time
import urllib.request
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

import XenAPI

log = logging.getLogger("vhlk-provider")
GIB = 1024 ** 3


# --------------------------------------------------------------------------- helpers

def run(cmd, **kw):
    log.debug("run: %s", " ".join(cmd))
    return subprocess.run(cmd, check=True, text=True, capture_output=True, **kw).stdout


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def own_vm_uuid():
    # Xen guests expose their domain UUID, which is the VM's UUID in XAPI.
    return Path("/sys/hypervisor/uuid").read_text().strip()


def head(url):
    """Size/ETag/Last-Modified of the final URL after redirects (no download)."""
    req = urllib.request.Request(url, method="HEAD")
    with urllib.request.urlopen(req, timeout=60) as r:
        return {
            "final_url": r.geturl(),
            "size": r.headers.get("Content-Length"),
            "etag": r.headers.get("ETag"),
            "last_modified": r.headers.get("Last-Modified"),
        }


def sha256_file(path, chunk=16 * 1024 * 1024):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(chunk):
            h.update(block)
    return h.hexdigest()


def wait_for_device(dev, timeout=60):
    path = Path("/dev") / dev
    deadline = time.time() + timeout
    while not path.exists():
        if time.time() > deadline:
            raise TimeoutError(f"{path} did not appear after attach")
        time.sleep(1)
    return str(path)


# --------------------------------------------------------------------------- XAPI

class Xapi:
    def __init__(self, url, user, password):
        self.session = XenAPI.Session(url)
        self.session.xenapi.login_with_password(user, password, "1.0", "vhlk-provider")
        self.x = self.session.xenapi
        self.vm = self.x.VM.get_by_uuid(own_vm_uuid())

    def close(self):
        try:
            self.x.session.logout()
        except Exception:  # noqa: BLE001 - best effort
            pass

    def create_vdi(self, sr_uuid, size_bytes, name, description="", other_config=None):
        sr = self.x.SR.get_by_uuid(sr_uuid)
        return self.x.VDI.create({
            "name_label": name,
            "name_description": description,
            "SR": sr,
            "virtual_size": str(size_bytes),
            "type": "user",
            "sharable": False,
            "read_only": False,
            "other_config": other_config or {},
            "xenstore_data": {},
            "sm_config": {},
            "tags": [],
        })

    @contextmanager
    def attached(self, vdi):
        """Attach a VDI to this VM, yield its /dev path, always detach."""
        userdevice = self.x.VM.get_allowed_VBD_devices(self.vm)[0]
        vbd = self.x.VBD.create({
            "VM": self.vm,
            "VDI": vdi,
            "userdevice": userdevice,
            "bootable": False,
            "mode": "RW",
            "type": "Disk",
            "unpluggable": True,
            "empty": False,
            "other_config": {},
            "qos_algorithm_type": "",
            "qos_algorithm_params": {},
        })
        try:
            self.x.VBD.plug(vbd)
            dev = wait_for_device(self.x.VBD.get_device(vbd))
            log.info("attached %s as %s", self.x.VDI.get_name_label(vdi), dev)
            yield dev
        finally:
            run(["sync"])
            try:
                if self.x.VBD.get_currently_attached(vbd):
                    self.x.VBD.unplug(vbd)
            finally:
                self.x.VBD.destroy(vbd)


# --------------------------------------------------------------------------- state

class State:
    """One JSON file: per source, the last HEAD result and the hashes already provided."""

    def __init__(self, path):
        self.path = Path(path)
        self.data = json.loads(self.path.read_text()) if self.path.exists() else {}

    def source(self, name):
        return self.data.setdefault(name, {"last_head": None, "provided": {}})

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=2, sort_keys=True))
        tmp.replace(self.path)


# --------------------------------------------------------------------------- one source

@contextmanager
def scratch_disk(xapi, cfg, label):
    """Temporary VDI, formatted and mounted; destroyed afterwards."""
    vdi = xapi.create_vdi(cfg["scratch_sr_uuid"], cfg["scratch_size_gib"] * GIB,
                          f"vhlk-scratch-{label}", "temporary, safe to delete")
    mountpoint = Path(cfg.get("scratch_mount", "/mnt/vhlk-scratch"))
    try:
        with xapi.attached(vdi) as dev:
            run(["mkfs.ext4", "-q", "-F", dev])
            mountpoint.mkdir(parents=True, exist_ok=True)
            run(["mount", dev, str(mountpoint)])
            try:
                yield mountpoint
            finally:
                run(["umount", str(mountpoint)])
    finally:
        xapi.x.VDI.destroy(vdi)
        log.info("scratch disk destroyed")


def provide(xapi, cfg, state, src, force=False, dry_run=False):
    name, url = src["name"], src["url"]
    st = state.source(name)

    info = head(url)
    log.info("[%s] HEAD size=%s etag=%s last-modified=%s",
             name, info["size"], info["etag"], info["last_modified"])
    if not force and st["last_head"] and all(
            st["last_head"].get(k) == info[k] for k in ("size", "etag", "last_modified")):
        log.info("[%s] unchanged since %s, nothing to do", name, st["last_head"]["checked"])
        st["last_head"]["checked"] = now()
        return None
    if dry_run:
        log.info("[%s] changed (or forced): would download and convert", name)
        return None

    with scratch_disk(xapi, cfg, name) as scratch:
        vhdx = scratch / f"{name}.vhdx"
        log.info("[%s] downloading %s", name, info["final_url"])
        subprocess.run(["curl", "-fL", "--retry", "5", "-C", "-", "-o", str(vhdx), url], check=True)

        sha = sha256_file(vhdx)
        log.info("[%s] sha256 %s", name, sha)
        st["last_head"] = {**info, "checked": now()}
        if sha in st["provided"] and not force:
            log.info("[%s] same content as VDI %s, skipping", name, st["provided"][sha]["vdi_uuid"])
            return None

        vsize = json.loads(run(["qemu-img", "info", "--output=json", str(vhdx)]))["virtual-size"]
        label = f"vhlk-{name}-{sha[:12]}"
        vdi = xapi.create_vdi(
            cfg["target_sr_uuid"], vsize, label,
            f"VHLK {name}, converted by vhlk-provider on {now()}",
            other_config={
                "vhlk.source": name,
                "vhlk.url": url,
                "vhlk.sha256": sha,
                "vhlk.etag": info["etag"] or "",
                "vhlk.provided_at": now(),
            })
        try:
            with xapi.attached(vdi) as dev:
                log.info("[%s] converting onto %s (%.1f GiB virtual)", name, dev, vsize / GIB)
                # -n: target exists; --target-is-zero: a fresh VDI reads as zeros,
                # so zero blocks are skipped and thin SRs stay thin.
                subprocess.run(["qemu-img", "convert", "-p", "-n", "--target-is-zero",
                                "-O", "raw", str(vhdx), dev], check=True)
        except Exception:
            xapi.x.VDI.destroy(vdi)       # never leave a half-written VDI behind
            raise

    record = {
        "vdi_uuid": xapi.x.VDI.get_uuid(vdi),
        "name_label": label,
        "sha256": sha,
        "virtual_size": vsize,
        "url": url,
        "head": info,
        "provided_at": now(),
    }
    st["provided"][sha] = record
    log.info("[%s] ready: VDI %s (%s)", name, record["vdi_uuid"], label)
    return record


def notify(cfg, record):
    """Optional hook: any command, gets the record as JSON on stdin."""
    cmd = cfg.get("notify_command")
    if cmd and record:
        subprocess.run(cmd, input=json.dumps(record), text=True, shell=True, check=False)


# --------------------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default="/etc/vhlk-provider/config.json")
    ap.add_argument("--source", help="only this source name")
    ap.add_argument("--force", action="store_true", help="download and convert even if unchanged")
    ap.add_argument("--dry-run", action="store_true", help="only check for changes")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    cfg = json.loads(Path(args.config).read_text())
    password = Path(cfg["xapi_password_file"]).read_text().strip()
    state = State(cfg.get("state_file", "/var/lib/vhlk-provider/state.json"))

    sources = [s for s in cfg["sources"] if not args.source or s["name"] == args.source]
    if not sources:
        log.error("no source named %s", args.source)
        return 2

    xapi = Xapi(cfg["xapi_url"], cfg["xapi_user"], password)
    failed = 0
    try:
        for src in sources:
            try:
                notify(cfg, provide(xapi, cfg, state, src, args.force, args.dry_run))
            except Exception:  # noqa: BLE001 - one source failing must not stop the others
                failed += 1
                log.exception("[%s] failed", src["name"])
            finally:
                state.save()
    finally:
        xapi.close()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
