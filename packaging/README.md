# Install RDNA4 Lab on Linux

Get one x86-64 package from the [stable release](https://github.com/parth-thakre/rdna4-lab/releases/latest) or the [experimental RX 9060 XT 16 GB release](https://github.com/parth-thakre/rdna4-lab/releases/tag/companion-v1.2.0-9060xt.3). You'll need Docker or Podman to run a model. The inference container and weights download separately when you choose a model.

| Distribution | File | Terminal install or launch |
|---|---|---|
| x86-64 Linux | `RDNA4-Lab-x86_64.AppImage` | `chmod +x RDNA4-Lab-x86_64.AppImage && ./RDNA4-Lab-x86_64.AppImage` |
| Fedora | `RDNA4-Lab-x86_64.rpm` | `sudo dnf install ./RDNA4-Lab-x86_64.rpm` |
| Debian 12+, Ubuntu 24.04+ | `RDNA4-Lab-amd64.deb` | `sudo apt install ./RDNA4-Lab-amd64.deb` |

To verify a download, save `SHA256SUMS` from the same release alongside the file. Run `sha256sum --check --ignore-missing SHA256SUMS` in that directory and check for `OK` next to your package.

The RPM and DEB need Python 3.11 or newer. Launch **RDNA4 Lab** from your app menu after installation. The AppImage includes Python and runs directly. If FUSE is unavailable, run `./RDNA4-Lab-x86_64.AppImage --appimage-extract` and open `squashfs-root/AppRun`. Keep the extracted folder in place.

[Choose a model and connect your apps](../docs/companion.md#pick-your-first-model)

## Commands

The installed command and package name remain `exl3-companion`. For the AppImage, replace the command name below with `./RDNA4-Lab-x86_64.AppImage`. From a checkout, use `packaging/exl3-companion`.

| Command | What it does |
|---|---|
| `exl3-companion open` | starts the service if needed, opens the page and shows the tray icon. The app menu runs this |
| `exl3-companion stop` | stops the service and the tray icon; a running model stays up |
| `exl3-companion stop --all` | stops the model and chat too, like Quit in the tray |
| `exl3-companion status` | says what is running; exit code 3 if the service isn't |
| `exl3-companion boot` | [starts the service and your last model with the computer](#start-at-boot), before anyone logs in; `--remove` undoes it |
| `exl3-companion game-hook` | makes the script that [pauses the model while you play](../docs/companion.md#pause-when-a-steam-game-starts) and prints the Steam launch options; `--remove` deletes it |
| `exl3-companion daemon`, `tray` | run one of them in the foreground |

- **The service** runs as the user unit `exl3-companion` (`journalctl --user -u 'exl3-companion*'`; after a restart it may have a number at the end). Without systemd it is a
  background process that logs to `~/.local/state/exl3-rdna4/companion.log`.
- **Port 8097 is fixed**, because apps are set up to use it. If `tabby_telemetry.py` has it, `open` asks before stopping it
  (`open --replace` doesn't ask). If something else has it, `open` says what.
- **After an update**, `open` replaces an older running service without touching the model. While a request or a task is
  running, or if the service doesn't say, it waits until the next time you open it.
- **The page's right to make changes** comes from a code in its address (`#c=…`) that works once, within 30 seconds. A
  bookmark or a second tab is read-only; open the app again for a new code. The lasting token stays in
  `~/.local/state/exl3-rdna4/control.token`.
- **The tray icon** needs a desktop with a tray. Stock GNOME has none; opening the app again always brings back the page.
- **Nothing starts by itself** unless you turn on [Start at login](../docs/companion.md#desktop-settings) or [start at boot](#start-at-boot).

## Start at boot

For a headless or always-on Linux machine with systemd, run this once as the user who runs the models, without `sudo`:

```bash
exl3-companion boot
```

From the next boot, RDNA4 Lab starts without a login and loads the model you left running, with the same settings. To pick the first model over SSH, connect with `ssh -L 8097:127.0.0.1:8097 <machine>`, run `exl3-companion open` there and open the address it prints in your own browser.

- **What it changes:** it writes and enables `~/.config/systemd/user/exl3-companion-boot.service`, and turns on lingering, which lets all your systemd user services run without a login. If your system doesn't allow that, it prints the one `sudo` command to run. It never replaces a unit you wrote or edited.
- **What stays off:** a model you stopped or paused, including for a game, and one started directly with `container/run.sh`. If the model fails while loading, or the computer goes down before it has loaded, it stays paused until you choose **Resume**, also after another reboot.
- **Slow starters:** it waits up to 5 minutes for the graphics card, Docker or Podman, and the drive with the weights. Then it gives up until the next boot, and the page and the log say why. It never downloads weights at boot. After an update, the first start can download a new runtime of about 7 GB, so restart the model once yourself before you rely on the next boot.
- **Graphics card access:** on Ubuntu and Debian, Podman and rootless Docker need your account in the `render` group to use the card before a desktop login. The command tells you if that's missing.
- **Logs:** `journalctl --user -u exl3-companion-boot`. `exl3-companion status` shows whether it's on.
- **Moved the AppImage?** Run `boot` again from its new path, and keep it on a drive that is there from the start. RPM and DEB upgrades keep the setting.
- **Chat and search:** Docker restarts them itself. With Podman, start them from **Apps** after a reboot.

Start at login can stay on. It finds the service already running and only adds the tray icon. To undo all this, run `exl3-companion boot --remove`. Lingering stays on in case other services need it. `loginctl disable-linger` turns it off.

## Remove the app

Quit the app from the tray or run the launcher with `stop --all` first. If you turned on start at boot, also run `boot --remove`. Delete the AppImage or remove `exl3-companion` with your package manager. Downloaded weights, container images, and user settings stay on disk.

## Building

A full build needs Git, Bash, curl, file, Rust with the `x86_64-unknown-linux-musl` target, and [nFPM](https://github.com/goreleaser/nfpm/releases). Run from the repository root. The local build never pushes a tag or publishes downloads.

```bash
packaging/build_release.sh              # all three packages, checksums, and release notes
packaging/build_appimage.sh             # needs cargo, curl and git
packaging/build_packages.sh             # also needs nfpm: https://github.com/goreleaser/nfpm/releases
packaging/build_appimage.sh --dry-run   # only assemble the AppDir, without downloading or compiling
python3 packaging/test_packaging.py
(cd packaging/tray && cargo test)
```

Packages land in `packaging/dist/`. Python, appimagetool and the AppImage runtime are pinned by SHA-256 in
`build_appimage.sh`. A local `exl3-tray` needs your glibc or newer; set `TRAY_TARGET=x86_64-unknown-linux-musl` for a static
one, as releases do.

From a checkout, `packaging/exl3-companion open` works without building anything. The tray icon appears once
`cargo build --release` has run in `packaging/tray`.

## Releasing

1. Set the new version in `serve/tabby_telemetry.py` (`VERSION`) and `packaging/tray/Cargo.toml`, then run `cargo check` in
   `packaging/tray` to update its lock file. `open` compares this number, so every release needs a new one.
2. Write `packaging/releases/<version>.md`. Check the profiles, benchmarks, and pinned inference image against the code being released. Run `.github/scripts/check_image.sh` with the pinned image commit available locally.
3. Run `packaging/build_release.sh` and check the files in `packaging/dist/`. A manual run of the `companion-release` workflow also builds and tests packages without publishing a release.
4. When ready to publish, push the tag `companion-v<version>`. The workflow rebuilds, verifies the checksums and publishes the three packages with the release notes. A version with a hyphen, such as `1.2.0-rc1`, becomes a pre-release and keeps the last stable version as latest.

Packages hold only files that git tracks, so `git add` a new file before you build.

## Phase 2: Tauri

The page, the service and its API stay as they are:

- The window loads `http://127.0.0.1:8097/#c=<code>`. It gets the code from `POST /api/system/launch-code`, with the token
  from `~/.local/state/exl3-rdna4/control.token` in the `X-EXL3-Token` header, after checking that the port is this user's.
- `exl3-companion daemon` becomes the sidecar. Keep starting it outside the window's process tree, as `open` does, so that
  closing the window doesn't stop it.
- Tauri's tray replaces `packaging/tray`; its menu logic (`View` in `src/main.rs`) can move over.
