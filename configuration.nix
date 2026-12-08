{ pkgs, lib, ... }:
{
  imports = [
    ./hardware-configuration.nix ./eac.nix ./browser.nix ./desktop.nix ./extras.nix ./ram-rgb.nix
    ./antigravity.nix ./orca.nix ./agent-tools.nix ./boot-splash.nix ./login-theme.nix
    ./desktop-assets/akitsu-control
  ];

  system.stateVersion = "26.11";
  networking.hostName = "doombox";
  networking.networkmanager.enable = true;
  time.timeZone = "America/Chicago";
  i18n.defaultLocale = "en_US.UTF-8";
  hardware.enableRedistributableFirmware = true;
  hardware.cpu.intel.updateMicrocode = true;
  zramSwap.enable = true;

  programs.fish.enable = true;
  programs.git.enable = true;
  fileSystems."/run/media/doomiestdoom/GameDrive" = {
    device = "/dev/disk/by-uuid/429f0786-3f16-4fa6-862f-e742289f80e7";
    fsType = "ext4";
    options = [ "nosuid" "nodev" "nofail" "x-systemd.device-timeout=10s" "x-gvfs-show" ];
  };
  fileSystems."/run/media/doomiestdoom/CachyOS" = {
    device = "/dev/disk/by-uuid/db992444-7987-48ac-af69-6c1b42463b2a";
    fsType = "btrfs";
    options = [ "subvol=@" "ro" "rescue=nologreplay" "nosuid" "nodev" "noexec" "nofail" "x-systemd.device-timeout=10s" "x-gvfs-show" ];
  };
  fileSystems."/run/media/doomiestdoom/CachyOS/home" = {
    device = "/dev/disk/by-uuid/db992444-7987-48ac-af69-6c1b42463b2a";
    fsType = "btrfs";
    depends = [ "/run/media/doomiestdoom/CachyOS" ];
    options = [ "subvol=@home" "ro" "rescue=nologreplay" "nosuid" "nodev" "noexec" "nofail" "x-systemd.device-timeout=10s" "x-gvfs-hide" ];
  };

  programs.steam.enable = true;
  users.users.doomiestdoom = {
    isNormalUser = true;
    uid = 1000;
    extraGroups = [ "wheel" "networkmanager" "video" "audio" ];
    shell = pkgs.fish;
  };
  services.pipewire = {
    enable = true;
    pulse.enable = true;
    alsa.enable = true;
    alsa.support32Bit = true;
  };
  security.rtkit.enable = true;
  services.qemuGuest.enable = true;
  services.spice-vdagentd.enable = true;
  hardware.bluetooth.enable = true;
  services.openssh = {
    enable = true;
    settings = {
      PermitRootLogin = "no";
      PasswordAuthentication = false;
      KbdInteractiveAuthentication = false;
    };
  };
  environment.systemPackages = with pkgs; [ chatgpt codex discord pciutils usbutils smartmontools vim wget seahorse btop];
  xdg.mime.defaultApplications."x-scheme-handler/codex" = "chatgpt.desktop";
  nix.settings = {
    experimental-features = [ "nix-command" "flakes" ];
    max-jobs = 3;
    cores = 4;
  };
  boot.loader.systemd-boot.configurationLimit = 6;
}
