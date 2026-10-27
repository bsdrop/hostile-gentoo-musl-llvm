# Physical service B complete content audit · 2026-10-27 UTC

The [physical service trial](physical-verity-service-own-key-nvme-20261027.md)
signed B after checking its image, tree, selected files and 13 module
signatures. It had **not** compared every logical file and SELinux xattr
against the sealed VM service B used as its source. This follow-up performed
that complete, after-the-fact comparison with
[`audit-physical-verity-service.py`](../scripts/audit-physical-verity-service.py).
It does not retroactively turn the earlier signature into a pre-sign audit.

## Isolated inputs and four verified views

The stopped [separate-media service clone](physical-verity-independent-gate-media-20261027.md)
was reflinked to another private root disk, ESP and own-key OVMF varstore on
the encrypted host Btrfs. QEMU added an empty third NVMe export disk, which
was never mounted or used and was removed after the trial. It used no guest
NIC or Virtio storage. Its 2 vCPUs and 4 GiB RAM were limited to host CPUs
10–11 with nice 10; the pre-existing server VM remained running. A temporary
printable LUKS keyslot was added only to the stopped root clone for UART
input. No key or password was logged or placed in QEMU arguments.

The own-key boot reached OpenRC and a confined `sysadm_t` administrator with
strict SELinux Enforcing. `BootCurrent=0004` selected the signed physical
service B UKI. Both `@verity-service-v2` and `@physical-service-B` existed in
the same encrypted top-level Btrfs store and reported `ro=true`. Their full
hash-tree SHA-256 values matched the previously pinned values:

| Image | Old VM service B | Physical service B |
| --- | --- | --- |
| ext4 UUID | `497928fe-b2c8-4dbf-92de-a698ecdc6e66` | `dab50f26-7014-4a96-8ae2-310b0552af8e` |
| dm-verity root | `4621f49468f62ac5c38dcdb7fcafaabd4e0f8842df4b8743cd6a5dc6bb58a441` | `e35b193c9e0ec37b100f2634da56b717a591057f159eff032628b116a4656e3c` |
| tree SHA-256 | `1779e3808ad6cbf0a87dff204a29c2512e0c4dd885413ac284493c433a96de2c` | `30c584daacf45e15fe17055cf35a78782e43032f63b5162de5c5f444860f623f` |

Before opening audit views, `veritysetup verify` passed the **complete** old
32 GiB image against its pinned tree, salt and root hash. Three extra
dm-verity mappings then used separate read-only data and tree loops. Four
read-only ext4 audit mounts used `noload,nosuid,nodev,noexec`:

| View | Mapper | SELinux labels |
| --- | --- | --- |
| old normal | `physical-audit-old` | on-disk |
| new normal | running `gentooshit-physical-verified-root`, mounted again without state overlays | on-disk |
| old content | `physical-audit-old-neutral` | temporary `context=system_u:object_r:mnt_t` |
| new content | `physical-audit-new-neutral` | temporary `context=system_u:object_r:mnt_t` |

The neutral mounts permitted the confined auditor to read `shadow_t` bytes
without relabeling either image or disabling SELinux. The normal mounts
preserved original labels for metadata inspection. Both copies of
`/etc/shadow` had identical SHA-256
`0a36a67de0a03ed3103944ba0e18eb1ba288469aa6adcf597e0461785ab7c38d`.

## Complete change set

`diff -qr --no-dereference` over the **entire** two content trees returned
exactly three lines and no error output. Its result-file SHA-256 was
`861b27d98035691ad1a894bac79ad217f9712dc88d31a609410a108430c74b0a`.
The display below omits the common `/run/physical-audit/` path prefix; the
digest covers the unabridged command output.

```text
Files old-content/etc/fstab and new-content/etc/fstab differ
Only in new-content/usr/lib/modules: 7.3.0-gentoo-u20261027PAMD4HVZ-strict
Files old-content/usr/lib/os-release and new-content/usr/lib/os-release differ
```

`rsync -aHAXn --delete --numeric-ids --itemize-changes` on the normal-label
mounts exited 0 with 50 expected lines and no error output: the two changed
files, 47 new module archive entries, and the module-parent directory time.
The full output SHA-256 was
`f75938306c42aa01f1ad6ecae911a3009082c803b59fcd2a3a9d3da49a4e4735`.
The old `/etc/fstab` had 340 bytes; B had 349, differing only in the exact
root mapper selector. The old `/usr/lib/os-release` had 275 bytes; B had 322,
with exactly `GENTOOSHIT_PHYSICAL_SERVICE_TRIAL="B-20261027"\n` appended.

The pinned physical module archive SHA-256 was
`a60db2de34ffd44218d37f667716cf270146f611d2659c3b6430c2f4e6a72708`.
The auditor checked each of its 47 members against the new tree: 28 files,
19 directories, exact bytes, type, mode, root ownership, timestamp and
SELinux xattr. The 14 `modules.*` index files had `modules_dep_t`; the other
33 entries, including 13 signed `.ko` files, had `modules_object_t`. The
installed build certificate matched its separately pinned SHA-256. The
earlier [live service gate](physical-verity-live-boot-gate-20261027.md)
independently checked all 13 PKCS#7 signatures.

The fixed auditor also walked **742,152 shared entries**, comparing type,
mode, UID/GID, link count, device number, size and times except for the
reviewed changes; all xattr names and values, including SELinux labels and
ACLs; symlink targets; exact directory entries; and hardlink topology. Its
complete `diff`, rsync and metadata checks passed. It then reran full
`veritysetup verify` over **both** 32 GiB data ranges and rechecked all four
live mappings and the archive digest. The final read-only audit ISO had full
SHA-256 `d192d84f72d090e3b0e4b82635d4bed0bad9d1c4c67ddb7c1b8f383e3790e1c2`;
the checker inside had SHA-256
`a815953715c2f7248166d4a5a4846e5ec7792c5d5db46dfe8d9904c39634e7df`.
The ISO was checked against a host-held digest from the verified-root shell
before execution. Its internal three-file list also passed.

The integrated run returned exit code 0 and
`reviewed-physical-service-delta`. Its private sanitized JSON report SHA-256
was `fa4b41a4e197bef51346a33e1ef94b17875b6eb18e3d13268578554801cd8e8b`.
A **copy** of the module tar with one byte flipped had SHA-256
`cff90b2d8e5f728843c036a48d53a11c26b56c6c289e04098e8e2b24e3658334`;
the same auditor rejected it with exit code 1 and
`physical module tar differs from independent archive pin`, without writing
a success report. Neither sealed root image or tar source was modified.

## Cleanup and limits

The four audit mounts, three extra dm-verity mappings and six extra loop
devices were closed. Only the two original live-root loops remained before
the guest shut down normally. The clone's temporary LUKS slot 3 was removed;
slots 0–2 and the original binary key still passed a test unlock. The
stopped OVMF varstore again passed the exact public own-key certificate gate,
with SHA-256 `0dee0cad13bb7989e379ca8b7788b34933c35ae54d22cb6fe82af7a4dbbf1f4b`.
The extracted ESP partition passed `fsck.fat -n`, and its complete raw disk
SHA-256 was `19677f7122d4d44c740a50c51c3576c5335d653a4fa21a4e4f1b53ecfb446811`.

This is strong **after-signing content evidence** for the exact disposable
physical B image. It does not prove the source/build toolchain was benign,
establish a repeatable **pre-sign** approval transaction, audit SELinux
policy behavior beyond unchanged bytes/labels, or supply a physical A slot,
state migration, real Intel/AMD/NVIDIA hardware validation and automatic
rollback. The auditor's fixed UUIDs, hashes, release and allowed delta are
specific to this trial; a later release needs newly reviewed independent
pins and a pre-sign gate.
