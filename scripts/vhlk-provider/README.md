# vhlk-provider

Standalone script (not part of the `hlkpipe` package). It runs inside a Debian
VM on the XCP-ng pool (`mhc-vhlk-provider`) and keeps ready-to-use VHLK disks
on an SR:

1. HEAD each VHLK URL; stop if size/ETag/Last-Modified are unchanged.
2. Create a temporary scratch VDI through XAPI, attach it to this VM, download
   the VHDX there, hash it.
3. Create the target VDI on the target SR, attach it, `qemu-img convert` the
   VHDX straight onto it (no second upload), detach and label it
   `vhlk-<name>-<sha12>` with the hash in `other-config`.
4. Record everything in a state file; destroy the scratch VDI.

The VDI is then turned into a controller template by hand (boot, MDT task
sequence, export). Status: untested against a real pool.

## Setup in the VM

```bash
sudo apt install git python3-venv qemu-utils curl e2fsprogs
git clone <hlkpipe repo> ~/hlkpipe
python3 -m venv ~/vhlk-venv
~/vhlk-venv/bin/pip install -r ~/hlkpipe/scripts/vhlk-provider/requirements.txt

sudo mkdir -p /etc/vhlk-provider
sudo cp ~/hlkpipe/scripts/vhlk-provider/config.example.json /etc/vhlk-provider/config.json
sudo install -m 600 /dev/null /etc/vhlk-provider/xapi-password    # then write the password into it
```

Edit `/etc/vhlk-provider/config.json` (pool master, SR UUIDs, VHLK URLs).
Config and password stay outside the repo.

## Run (as root: it formats and mounts disks)

```bash
sudo ~/vhlk-venv/bin/python ~/hlkpipe/scripts/vhlk-provider/vhlk_provider.py --dry-run
sudo ~/vhlk-venv/bin/python ~/hlkpipe/scripts/vhlk-provider/vhlk_provider.py --source hlk-24h2
```

First real run: check `/sys/hypervisor/uuid` exists, that disks hot-plug
without a reboot, and that `scratch_size_gib` fits the VHDX.
