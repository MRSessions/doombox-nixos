# doombox NixOS

The NixOS 26.11 configuration for the x86_64 Doombox desktop. The host uses Niri, Noctalia, SDDM, the CachyOS EAC kernel, and systemd-boot. Hardware modules configure the G.Skill RAM lighting, Vancer Akitsu mouse, FiiO audio, and SOOMFON controller.

## Build or restore

From a checkout, build the locked configuration as a regular user:

```sh
nix build --no-link --no-update-lock-file '.#nixosConfigurations.doombox.config.system.build.toplevel'
```

On the original machine, activate it and make it the boot default:

```sh
sudo nixos-rebuild switch --flake '.#doombox'
```

For a fresh installation, check the root and EFI filesystem UUIDs in `hardware-configuration.nix` and the GameDrive and CachyOS mounts in `configuration.nix` against `lsblk -f`. Set the local account password during installation. App sign-ins and the user keyring are managed separately.

## Update

Run these from the checkout you want to maintain:

```sh
nix flake update &&
sudo nixos-rebuild switch --flake '.#doombox'
```

The checkout and `/etc/nixos` are separate directories. To keep future changes in Git, edit the checkout, rebuild from it, and commit the tested changes, including `flake.lock`. Helium, custom Niri, and several locally packaged apps have explicit versions in their module files. Chrome and Bitwarden were installed in the user's separate Nix profile.

## Configuration layout

- `configuration.nix` imports the host modules and defines users, mounts, networking, and system packages.
- `eac.nix`, `boot-splash.nix`, and `login-theme.nix` configure the kernel, boot splash, and login screen.
- `desktop.nix` seeds desktop files from `desktop-assets/home/` on first login. Existing home files are preserved.
- `extras.nix` seeds audio, OBS, and OpenDeck files from `extra-assets/home/`. These are the original NixOS seeds. Later edits in the live streaming apps are separate.
- `ram-rgb.nix` and `desktop-assets/akitsu-control/` contain the RAM lighting service and the mouse configurator.

## Restore the current desktop preferences

`desktop-settings/` holds the current Niri, Kitty, btop and Noctalia preferences. They include the Capitaine cursor, stacked-window navigation, terminal and btop transparency, the active pixel sakura wallpaper, and the ChatGPT launcher that uses the Niri cursor. The original first-login defaults are in `desktop-assets/home/`.

After first login, preview the differences from the repository root:

```sh
rsync -rcni desktop-settings/ "$HOME/"
```

To apply the saved preferences, run as the desktop user:

```sh
rsync -rci desktop-settings/ "$HOME/" &&
gsettings set org.gnome.desktop.interface cursor-size 40 &&
niri validate &&
niri msg action load-config-file
```

Noctalia clipboard contents, notification history, app sign-ins and keyrings belong to the local user and are excluded.
