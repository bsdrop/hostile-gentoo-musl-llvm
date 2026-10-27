# UEFI HD geometry and duplicate ESP GUID gate · 2026-10-27

The physical ESP verifier previously compared each UEFI `HD(...)` boot path's
partition number and GPT PARTUUID with the mounted ESP, but accepted any
partition start and length. A stale boot entry with the right GUID but the
wrong LBA range could therefore pass that part of the check. Reflinking a
whole disk image also copies its GPT partition GUIDs; if both copies are
attached, a short `HD(...)` path can be ambiguous.

The verifier now reads the target partition's start and size from kernel
sysfs, converts Linux's 512-byte sector counts to the disk's logical block
units, and compares both numbers with **each** active A/B `HD(...)` entry.
It enumerates kernel-visible block devices and requires exactly one
partition bearing the reviewed PARTUUID, with the same major:minor identity
as the mounted `/dev/disk/by-id/` ESP. A second topology pass after file
hashing also rechecks uniqueness and geometry. The UEFI [Hard Drive Media
Device Path](https://uefi.org/specs/UEFI/2.10/10_Protocols_Device_Path_Protocol.html)
defines the partition number, starting LBA, size in logical blocks and GPT
signature fields used for this comparison.

The running enforcing-SELinux Gentoo/OVMF VM's actual `/dev/vda1` had kernel
identity `253:1`, start `2048` and length `2097152` logical blocks. Its
`Boot0007` A and `Boot0008` B entries both carried
`HD(1,GPT,dd909d0d-27e8-40cf-ab97-f13e107b40f0,0x800,0x200000)`;
the new checks accepted that live pair. Replacing only B's start with
`0x900` was rejected with `Boot0008 does not select the reviewed ESP and B
slot`. The test transferred only public verifier source to `/run`, removed
it afterward and did not write the ESP or NVRAM. The running ESP remains
writable, so this is a live geometry component check, **not** a new full
production-mode ESP pass under the read-only-superblock rule.

Host tests additionally rejected a second sysfs partition with the same
PARTUUID, a wrong size, missing `HD(...)` geometry and a misaligned 4K
logical-sector conversion. The unmodified host's own GPT ESP geometry was
also read successfully. The duplicate-GUID case was synthetic: no second
disk with a copied GUID was attached to the running VM. Kernel visibility
does not prove that firmware sees exactly the same device set, and this gate
still cannot prove that firmware followed the selected entry. A physical
acceptance run needs a genuinely read-only physical ESP and the complete
own-key Secure Boot and hardware boot checks. A separate rescue boot would
need its own `BootCurrent` policy.
The [subsequent clone trial](read-only-esp-full-gate-20261027.md) exercised
these geometry checks inside the complete gate with a read-only vfat
superblock; the clone had already booted from that ESP.
