# HCKPipe — Design choices for HLK test environments

Dec 2, 2026 · @cesaire

## Context

HCKPipe provisions HLK test environments on XCP-ng and runs HLK test projects on them automatically. Each environment needs three VMs: an HLK controller, a test machine (SUT) and a support machine.

The controller's HLK version must match the OS of the clients under test. Whether HCKPipe prepares whole environments ahead of time or builds the clients fresh for each campaign is still open (see the open question below).

## Decision summary

We take the controller from Microsoft's VHLK and add our own tools to it with an MDT custom task sequence. Clients are built from our existing autotest images.

- **Controller:** the VHLK for each HLK version, converted from VHDX to VHD and imported into XCP-ng. One MDT custom task sequence, the same for every HLK version, adds OpenSSH, our accounts and other tools. The result is exported once as an XCP-ng template.
- **Clients (test and support):** clones of the managed autotest Windows images, configured over SSH.
- **Pairing:** each HLK test pool belongs to one controller, with one HLK version and one client OS, identified by a tag of our own.

The overall architecture is on the [HCKPipe whiteboard](https://claude.ai/artifact/DPLZ1Sf3zbgwvqPFMeS7Y5).

## Why one controller image, not three images

Only the controller depends on the HLK version, so it is the only image we maintain per version. The alternative was three images per version: controller, test VM and support VM.

- **Test and support only look identical.** Two clones of the same image share a SID, which causes duplicate-SID problems on the network and in HLK. Avoiding that means a sysprep at some point.
- **Sysprep has to come first.** Generalizing a machine after the HLK client is installed breaks its registration with the controller. So two client images per version means maintaining sysprep and ordering steps as well.
- **Clients already exist.** The autotest images are maintained Windows VMs already, so a second set of client images would duplicate them.

The result is one image to maintain per HLK version instead of three.

## Controller image: VHLK plus an MDT task sequence

VHLK gives us Windows Server and HLK already installed and tested by Microsoft, so we maintain no Server media, no WIM images and no OS installation. MDT only adds what HLK lacks, such as OpenSSH, our accounts and our tools, so they are all managed in one place.

| Criterion | VHLK + MDT (chosen) | VHLK alone | Full MDT build |
| --- | --- | --- | --- |
| OS and HLK install | Microsoft | Microsoft | Us |
| Server media and WIM images to maintain | None | None | One per Server version |
| Extra tools (OpenSSH, accounts, others) | One MDT task sequence | Separate scripts | In the build task sequence |
| New HLK version needs | Download a new VHLK | Download a new VHLK | New task sequence, maybe a new Server version |

The controller is built once per HLK version:

1. Download the VHLK, convert it from VHDX to VHD and import it into XCP-ng. Converted VHLK images import quickly and without problems.
2. Start the custom task sequence with `LiteTouch.vbs` from the running VM. The VHLK has no SSH yet, so use WinRM or the VM console. That is acceptable for a one-time step per version.
3. The task sequence installs OpenSSH, creates our accounts and installs our tools.
4. Export the result as an XCP-ng template, which HCKPipe clones from then on.

The task sequence must not rename the controller or join it to a domain. Its HLK database is tied to its current name, so the rules set no `OSDComputerName` and no domain-join properties.

## Clients: autotest images, configured over SSH

The clients need no OS install: our autotest images already give us ready Windows clients. HCKPipe clones them and configures each clone over SSH.

The configuration can run in one of two ways:

- **Scripts over SSH:** HCKPipe copies the needed `.ps1` scripts and runs them, getting an exit code and output for each step.
- **An MDT custom task sequence:** HCKPipe starts `LiteTouch.vbs` over SSH on the running VM, with no ISO or WinPE. This keeps the client tools in the same deployment share as the controller's, but LiteTouch expects an interactive session, so it is launched through a scheduled task, and the result is read from `BDD.log` or MDT monitoring.

Either way, the configuration covers:

1. Renaming the network interfaces (management and test NICs, by MAC address).
2. Installing ndprotfix and other test tools.
3. Installing the driver under test and its test-signing setup.
4. Installing the HLK client from the paired controller's `HLKInstall` share.

Moving the clients into their machine pool and setting them to Ready is done on the controller, through the HLK API.

## Controller and pool pairing

Each HLK test pool is tied to exactly one controller, which fixes its HLK version and client OS. Clients are only ever registered with the controller of their own environment.

- **Identification:** a tag of our own on the XCP-ng objects, covering at least the HLK version and the client OS build. The exact format is still open.
- **Environment as one unit:** If whole environments are prepared ahead (option A below), a controller and its clients are cloned, snapshotted and reverted together. A client snapshot reused with another controller would leave unknown or duplicate machines in the HLK database.
- **Isolation:** every clone of a controller has the same machine name, so each environment runs on its own private network. The controller is never renamed or sysprepped, because its HLK database is tied to its name.

## Open question: prepare clients ahead, or per campaign?

We have not yet chosen when the HLK clients are set up. Both options use the same controller template and the same client configuration steps; they differ in what is prepared ahead and what is built for each campaign.

- **Option A, whole environment prepared ahead:** during the prep step, the clients are cloned from the autotest images, configured, given the HLK client and registered. The controller and its clients are then snapshotted as a set, and each campaign reverts that set. The controller task sequence can also copy the client installer from its `HLKInstall` share to the deployment share, so clients can be prepared separately. Since every clone of a VHLK template has the same machine name, the copy matches every clone, to be confirmed on one client.
- **Option B, controller only:** only the controller template is prepared. Each campaign starts a fresh controller clone and fresh autotest clones, and installs the HLK client straight from the running controller's `HLKInstall` share. Everything is destroyed at the end of the campaign.

|  | A: whole environment prepared | B: controller only |
| --- | --- | --- |
| Prepared ahead | Controller and clients, as a set | Controller template only |
| Time per campaign | Fastest (revert snapshots) | A few minutes more (client install and registration) |
| State at the start of a campaign | Whatever the snapshot holds | Always clean: empty HLK database, current autotest image |
| Client installer copy | Useful | Not needed: the controller is running when clients are installed |
| What can go stale | Snapshots vs autotest updates and driver changes | Only the controller template |
| HCKPipe logic | Cache keys, set snapshots, invalidation | Create, configure, run, destroy |

B is simpler to build and to test, and starts every campaign from a clean state. A saves a few minutes per campaign. A could also be added later on top of B, as an optimization, if campaign start time turns out to matter.

## Alternatives considered

We looked at two other ways to get a controller, and set both aside.

- **Full MDT build:** install Windows Server (Desktop Experience, since HLK Studio needs a GUI) and HLK from scratch with `HLKSetup.exe /q`. It gives full control, but means maintaining Server media and WIM images, and a build task sequence per HLK version. That is the maintenance burden the chosen approach avoids. It stays the fallback for an HLK version with no VHLK.
- **VHLK alone:** the same controller, with OpenSSH, accounts and tools added by separate scripts after import. It works, but keeps those tools outside MDT, apart from the rest of our tooling.
