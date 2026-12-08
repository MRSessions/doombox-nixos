{ config, lib, pkgs, ... }:
let
  user = "doomiestdoom";
  home = config.users.users.${user}.home;
  seed = ./desktop-assets/home;
  niri = import ./desktop-assets/niri/package.nix { inherit pkgs lib; };
in
{
  programs.niri = { enable = true; package = niri; };
  programs.fish = {
    enable = true;
    interactiveShellInit = "zoxide init fish --cmd cd | source";
  };
  fonts = {
    packages = with pkgs; [ noto-fonts nerd-fonts.caskaydia-cove ];
    fontconfig.defaultFonts = {
      monospace = [ "Noto Sans Mono" "CaskaydiaCove Nerd Font" ];
      sansSerif = [ "Noto Sans" ];
    };
  };
  programs.dconf.profiles.user.databases = [{
    settings."org/gnome/desktop/interface".font-name = "Noto Sans 10";
  }];
  programs.dconf.enable = true;
  services.displayManager = {
    defaultSession = "niri";
    sddm.enable = true;
    sddm.wayland.enable = true;
  };
  security.polkit.enable = true;
  services.gvfs.enable = true;
  services.udisks2.enable = true;
  services.pipewire = {
    enable = lib.mkDefault true;
    pulse.enable = lib.mkDefault true;
    alsa.enable = lib.mkDefault true;
  };
  environment.systemPackages = with pkgs; [
    fishPlugins.pure fishPlugins.autopair zoxide
    noctalia kitty nautilus jq xwayland-satellite
    mpvpaper mpv socat capitaine-cursors adwaita-icon-theme
    (python3.withPackages (ps: [ ps.xlib ]))
  ];
  environment.sessionVariables.TERMINAL = "kitty";
  # Niri launches Noctalia in an app-niri-noctalia-<pid>.scope at login.
  systemd.user.units."app-niri-noctalia-.scope" = {
    overrideStrategy = "asDropin";
    text = ''
      [Scope]
      TimeoutStopSec=5s
    '';
  };
  # Seed editable settings once; rebuilding the system preserves subsequent user edits.
  systemd.services.doombox-desktop-seed = {
    description = "Install Doombox desktop settings for the first login";
    requiredBy = [ "display-manager.service" ];
    before = [ "display-manager.service" ];
    unitConfig.RequiresMountsFor = home;
    serviceConfig = {
      Type = "oneshot";
      User = user;
      UMask = "0077";
      RemainAfterExit = true;
    };
    path = [ pkgs.coreutils pkgs.findutils ];
    script = ''
      marker="${home}/.local/state/doombox-desktop-v2"
      [ ! -e "$marker" ] || exit 0
      cd ${seed}
      while IFS= read -r -d "" file; do
        dest="${home}/''${file#./}"
        [ ! -e "$dest" ] && [ ! -L "$dest" ] || continue
        mode=600
        [ ! -x "$file" ] || mode=700
        install -Dm"$mode" "$file" "$dest"
      done < <(find . -type f -print0)
      touch "$marker"
    '';
  };
}
