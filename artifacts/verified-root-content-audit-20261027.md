# Verified-root A/B content audit · 2026-10-27 UTC

This follow-up audits the *logical files* inside the reflinked A and B ext4
images from the [A/B trial](verified-root-ab-reflink-trial-20261027.md). It
uses the same isolated VM disk and the already enrolled VM Secure Boot keys.
The original five VMs and source disks are untouched. The audit VM runs with
one vCPU, 4 GiB RAM, `nice 10`, and host CPU affinity 4–5.

## Read-only comparison boundary

The VM booted signed A (`BootCurrent=0008`). Its normal root was read-only
ext4 on dm-verity, and SELinux stayed Enforcing. The encrypted Btrfs image
store exposed the private read-only A and B subvolumes. The audit opened B
with the pinned service-v2 root hash, then mounted both verified images as
read-only ext4 with `noload,nosuid,nodev,noexec`. Both mappings reported
`status: verified` and `mode: readonly`.

SELinux correctly denied a direct `sysadm_t` read of `shadow_t` in the normal
mounts. The audit therefore used *two additional dm-verity mappings* with
the same A/B root hashes, mounted read-only with the temporary
`context=system_u:object_r:mnt_t` option. This changes the effective label
only on those audit mounts; it does not relabel either image, disable SELinux,
or alter the installed policy. It deliberately grants the audit process
broader read access inside a private, root-owned directory. The content mounts can read `shadow_t` and
other files for complete byte comparison. Their overridden label would hide
the true on-disk label, so metadata comparison uses the original mounts.

| Audit mount | dm-verity mapping | SELinux view |
| --- | --- | --- |
| `/run/gentooshit-audit/a` | `gentooshit-verified-root` | on-disk labels |
| `/run/gentooshit-audit/b` | `gentooshit-audit-b` | on-disk labels |
| `/run/gentooshit-audit/a-neutral` | `gentooshit-audit-a-neutral` | temporary `mnt_t` |
| `/run/gentooshit-audit/b-neutral` | `gentooshit-audit-b-neutral` | temporary `mnt_t` |

The [audit tool](../scripts/audit-verified-root-b-trial.py) requires four
separate dm-verity mappings, their exact A/B root hashes, read-only ext4
mount flags, the expected SELinux contexts, no nested mounts, and Enforcing
mode. It runs `diff -qr --no-dereference` over the content mounts and
`rsync -aHAXn --delete --numeric-ids --itemize-changes` over the normal
mounts. `diff` compares file bytes directly and catches added, removed or
changed paths, including symlink targets. The rsync dry run compares mode,
owner/group, times, ACLs, xattrs including SELinux labels, and hardlink
layout, and detects destination-only paths. The tool accepts only the exact
`usr/lib/os-release` size/time/content change and independently checks that
B's bytes equal A's bytes plus the one reviewed release-marker line. It
fails on tool errors or any extra output.

Inside the booted verified-A guest, after opening the four mappings with
the exact service-v1/service-v2 manifest geometry and mounting them as above:

```sh
python3 /run/gentooshit-audit/audit.py \
  --old-labeled /run/gentooshit-audit/a \
  --new-labeled /run/gentooshit-audit/b \
  --old-content /run/gentooshit-audit/a-neutral \
  --new-content /run/gentooshit-audit/b-neutral
```

`audit.py` is an unchanged copy of the linked repository script. The script
checks the actual mounts and dm-verity status before comparing any files.
Both copies had SHA-256
`0de88738f319621150529c10fa241ee1cf0ff49840759126cacb2e161fdf10ba`.

## Observed result

The first complete rsync checksum pass (`-aHAXcn`) reported only
`>fcst...... usr/lib/os-release`. A separate `--delete` metadata pass
reported only `>f.st...... usr/lib/os-release` and exited zero. A complete
byte-for-byte `diff -qr --no-dereference` reported only that same path and
exited one, its documented “files differ” status. The A release file was
227 bytes; B was 275 bytes with exactly
`\nGENTOOSHIT_VERIFIED_RELEASE="B-trial-20261027"\n` appended.
An isolated pair of `/run` test files with different `etc_t` and `shadow_t`
labels produced `.f........x f` in the same rsync metadata mode, confirming
that this invocation reports SELinux-label xattr drift rather than silently
omitting it.

The integrated checker completed another full byte comparison and metadata
pass, returned zero, and printed `verified-one-file-change`. Its report
recorded the A file as 227 bytes with SHA-256
`e71e9336b233dd41c01a09006f787d1ab8a3caaf7ac302e7cd590f02fdceb309`
and B as 275 bytes with SHA-256
`785931a2f2fefc96e46e961e738d46a4bb7c07fd8ab275cb8d850cf05a273c4b`.
All four mappings had the expected root hashes and reported verified,
read-only status. SELinux stayed Enforcing; audit lost and backlog were zero.
The extra mounts, mappings and loop devices were closed in the guest, which
then shut down normally. The stopped OVMF varstore again passed the exact
own-key PK/KEK/db check, and no process held the disposable audit disk.
No command targeted an older VM. At the final process check, four of the
five older QEMU PIDs were still alive; PID `3378651` had exited during this
trial, with no matching host OOM or kernel kill event in the accessible
journal. Its reason for exit was not established here.

## Limits

This is an after-the-fact audit of a previously signed, disposable VM B
candidate. It does **not** retroactively make the candidate builder or host
signer trustworthy. The signer still needs a trusted, independent build and
change inventory **before** it approves a new root hash. dm-verity authenticates
blocks read during this audit; the earlier full `veritysetup verify` covered
all 32 GiB of B, including unused filesystem blocks. Neither check proves
that build inputs were benign. No physical host, watchdog, shared `/var` and
`/home` rollback, or anti-rollback freshness is claimed here.
