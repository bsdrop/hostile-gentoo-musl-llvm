# 05 · Wayland and PipeWire — no X server, no PulseAudio, seatd instead of elogind

How the display and audio stack was installed without Xorg, XWayland, or a PulseAudio daemon. The elogind
blocker is summarized here; full detail is in [07-exceptions.md](07-exceptions.md) (E14/E15).

## Installed

`media-video/pipewire`, `media-video/wireplumber`, `dev-libs/wayland`, `dev-libs/wayland-protocols`,
`sys-auth/seatd`, `sys-auth/pam_xdg`, `media-libs/mesa`, `sys-apps/dbus`, and the `selinux-wayland` and `selinux-seatd`
policy modules. The refreshed installer also requests `gui-wm/sway`, `gui-apps/foot`,
`gui-apps/swaybg`, and `gui-apps/wmenu`, so a fresh installation has a compositor,
terminal, background helper, and Wayland-native menu. It installs
`/etc/gentooshit/sway.conf` with working key bindings; a user-owned
`~/.config/sway/config` overrides it. The historical build completed on musl/clang/LTO;
the 2026-10-25 refresh is tracked separately in [11-refresh-validation.md](11-refresh-validation.md).
`dbus` and `seatd` run as OpenRC services.

## No X server or XWayland

`mesa` is built with `USE="-X wayland vaapi vulkan"`, and no `x11-base/xorg-server` is installed.
`VIDEO_CARDS="virtio virgl"` targets QEMU's virtio-gpu. The one indirect problem: under
`FEATURES=test`, GUI library test dependencies pull `xorg-server` and `mesa[X]` (see
[04-selinux.md](04-selinux.md), E11). This stack is therefore installed with command-scoped
`FEATURES=-test`; global `test` stays on.
The refreshed 2026-10-25 tree still installed small X protocol libraries `libXau` and `libXdmcp`
as transitive dependencies. The design target is **no Xorg or XWayland server**, not a filesystem
with zero `x11-libs/*` packages. The guest verifier checks both server packages are absent.
The Wayland SELinux policy also refers to `user_fonts_t`, defined by
`sec-policy/selinux-xserver`. That package contains policy only; it does not install
`x11-base/xorg-server`. In the refreshed run, `selinux-wayland` merged but its policy
load failed in all stores until this missing policy dependency was identified. The
installer now merges `selinux-xserver` first and checks that `xserver` and `wayland`
modules actually loaded in targeted and strict stores. A successful package merge alone
is insufficient evidence that SELinux policy is active.

## No PulseAudio

`pipewire` is built with `sound-server pipewire-alsa -pulseaudio`, and no
`media-sound/pulseaudio-daemon` is installed. This gives ALSA applications a native PipeWire backend
without a PulseAudio daemon. The disk launcher exposes a QEMU HDA device even in headless mode;
`GENTOO_AUDIO_BACKEND=pipewire` routes its output to the host's PipeWire service when available.

## seatd instead of elogind

The initial target included `elogind`, but `elogind-257.16` did not compile on musl (E14):
`src/libelogind/sd-journal/journal-file.h` references an incomplete `struct stat`. musl needs an
explicit `<sys/stat.h>`, which glibc pulls in transitively, and clang treats the result as an error.
elogind on musl is a known-hard port.

The seat and session manager used instead is standalone `seatd` (`sys-auth/seatd` with `server`,
`-elogind`). `-elogind` is set on `pipewire`, `wireplumber`, `seatd`, `polkit`, and `dbus`, and seatd
runs as the seat daemon. The final `make.conf` uses global `-elogind`, with the per-package overrides
recording the affected stack.

The refreshed installer creates a normal `desktop` user in the `seat`, `video`, and `audio` groups,
with the supplied SSH public key and a random password that is not recorded. It ensures `pam_xdg`
runs before `pam_openrc` in the login stack so an interactive session gets a private `XDG_RUNTIME_DIR`.
After the full world rebuild, `scripts/reconcile-pam.sh` applies the current pambase
`system-login` update if Portage queued one, saving the previous file. That template
also supplies `pam_selinux` close/open session transitions. The helper verifies those
entries and keeps the project's private `0077` umask; a package merge by itself does
not activate a protected PAM configuration update.
The targeted-policy default login mapping is changed to confined `user_u`; the home directory is
mode `0700`, and PAM applies a `0077` session umask without the user-private-group relaxation.
For strict/enforcing boots, the installer generates a tmpfiles rule for the
actual desktop UID so `/run/user/$UID` exists with mode 0700 and the
`user_runtime_t` label before PAM login. The reviewed `desktop_runtime`
SELinux module supplies the narrow PipeWire and WirePlumber permissions found
in the VM trial; see [04-selinux.md](04-selinux.md). The enforcing guest reboot
then reached a headless Sway output and a PipeWire HDA analog sink.
The original WirePlumber mmap grant applied to all `etc_t` files. The current
module uses a dedicated label for `/etc/wireplumber/*.conf`; the
[follow-up trial](../artifacts/selinux-postmerge-hook-20261026.md#2026-10-29-wireplumber-config-type)
kept the HDA sink working under strict/Enforcing.
The [pam_xdg manual](https://www.sdaoden.eu/code-pam_xdg.html) documents that session behavior.
From a root SSH shell, run `passwd desktop` to set a known console password. Then log in as
`desktop` on the VM console and run `start-gentoo-desktop`. That command starts a D-Bus session,
PipeWire/WirePlumber and sway, then stops those session processes on logout.
`foot` is the terminal and Mod+D opens `wmenu-run`. There is no
desktop autologin or sudo grant.

## Compositors and desktops

On the hardened full-LTO base, with XWayland off (`-X`):

- Hyprland (via the third-party `hyproverlay` overlay) and wlroots-based sway both build and run on
  musl/clang/LTO.
- GNOME and KDE do not build on musl because they require logind (elogind or systemd), which is not
  available here (E14, and findings F9). This is recorded as a blocker, and is the reason for the
  second image on glibc.

Results are tracked in [08-findings.md](08-findings.md).

## Optional sibling rice

The `labwc-fusion` rice currently lives in the sibling checkout
`../openbsd-labwc/rice/`; it is not part of this repository or the reproducible
Gentoo image. Its README names Gentoo, and `ricectl` detects `/etc/gentoo-release`,
but the checkout has no `os/gentoo/install.sh` or Gentoo autostart adapter yet.
The launcher prefers fuzzel, then falls back to rofi and wofi. Keep this image's
no-XWayland boundary by using the rice's Wayland-native fuzzel path and checking
all applets before treating the rice as a supported profile. Labwc, Waybar,
Mako, fuzzel, and their SELinux domains also need a separate Gentoo package and
policy trial; the current installation uses sway and foot.
