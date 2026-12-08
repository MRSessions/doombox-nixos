{ chaotic, config, lib, pkgs, ... }:
let
  # Build Nyx packages against the exact Nixpkgs revision used for its cache.
  vendor = import chaotic.inputs.nixpkgs {
    system = "x86_64-linux";
    config.allowUnfree = true;
    overlays = [ chaotic.overlays.default ];
  };
  gamingKernel = vendor.linuxPackages_cachyos-eac-bin;
  loader = vendor.systemd-boot-cachyos-signed;
  eacLibraries = [ pkgs.systemd pkgs.stdenv.cc.cc.lib ];
  eacSetup = pkgs.fetchurl {
    name = "easyanticheat_eos_setup";
    url = "https://modules-cdn.eac-prod.on.epicgames.com/service/linux_x64/easyanticheat_eos_setup";
    hash = "sha256-98oWSxibiBl+2KcEG65UMQ9R2FntJoU8g3A+G+jUWAw=";
  };
  eacTools = pkgs.runCommand "epic-eac-setup" { nativeBuildInputs = [ pkgs.makeWrapper ]; } ''
    install -Dm755 ${eacSetup} "$out/libexec/easyanticheat_eos_setup"
    mkdir -p "$out/bin"
    makeWrapper "$out/libexec/easyanticheat_eos_setup" "$out/bin/easyanticheat_eos_setup" \
      --set NIX_LD ${pkgs.stdenv.cc.bintools.dynamicLinker} \
      --set NIX_LD_LIBRARY_PATH ${lib.makeLibraryPath eacLibraries}
  '';
in
{
  assertions = [{
    assertion = pkgs.stdenv.hostPlatform.system == "x86_64-linux";
    message = "The CachyOS signed gaming kernel requires x86_64.";
  }];

  boot.kernelPackages = gamingKernel;
  boot.kernelParams = [
    "lockdown=integrity"
    "module.sig_enforce=1"
    "intel_iommu=on"
    "iommu.passthrough=0"
    "sysctl.kernel.kexec_load_disabled=1"
  ];
  security.lsm = lib.mkForce [ "landlock" "lockdown" "yama" "integrity" "bpf" ];
  boot.initrd.availableKernelModules = [
    "ahci" "nvme" "xhci_hcd" "xhci_pci" "usb_storage" "uas" "sd_mod"
    "virtio_pci" "virtio_blk" "virtio_scsi" "virtio_gpu"
  ];

  boot.loader.grub.enable = false;
  boot.loader.efi.canTouchEfiVariables = false;
  boot.loader.systemd-boot = {
    enable = true;
    # The standard NixOS builder writes the default entry for each generation.
    # Publish the original signed loader at both paths on this disk's own ESP.
    extraInstallCommands = ''
      esp=${lib.escapeShellArg config.boot.loader.efi.efiSysMountPoint}
      for destination in EFI/systemd/systemd-bootx64.efi EFI/BOOT/BOOTX64.EFI; do
        ${pkgs.coreutils}/bin/install -Dm644 ${loader}/systemd-bootx64.efi.signed "$esp/$destination.new"
        ${pkgs.coreutils}/bin/mv -f "$esp/$destination.new" "$esp/$destination"
      done
    '';
  };
  # The NixOS generation installer above owns EFI updates.
  systemd.services.systemd-boot-update.enable = false;

  services.xserver.videoDrivers = [ "nvidia" "modesetting" ];
  hardware.nvidia = {
    branch = "stable";
    open = true;
    modesetting.enable = true;
  };
  hardware.graphics = {
    enable = true;
    enable32Bit = true;
  };
  nixpkgs.config.allowUnfree = true;
  nixpkgs.config.nvidia.acceptLicense = true;
  environment.systemPackages = [
    (pkgs.callPackage ./epic-launcher.nix {})
    eacTools
    pkgs.efibootmgr
    pkgs.sbctl
    pkgs.sbsigntool
    pkgs.tpm2-tools
  ];
  environment.etc."secureboot/cachyos-eac-ca.crt".source = loader.certificate;
  nix.settings.extra-substituters = chaotic.nixConfig.extra-substituters;
  nix.settings.extra-trusted-public-keys = chaotic.nixConfig.extra-trusted-public-keys;

  security.polkit = {
    enable = true;
    enablePkexecWrapper = true;
  };
  programs.nix-ld = {
    enable = true;
    libraries = eacLibraries;
  };
  # Epic's installer deploys the service payload and authorizes the invoking user.
  systemd.tmpfiles.rules = [
    "d /usr/local/bin 0755 root root -"
    "d /usr/lib/systemd/system/sockets.target.d 0755 root root -"
  ];
  systemd.sockets.easyanticheat_eos = {
    wantedBy = [ "sockets.target" ];
    socketConfig.ListenSequentialPacket = "@easyanticheat_eos";
  };
  systemd.services.easyanticheat_eos = {
    description = "Easy Anti-Cheat (Epic Online Services)";
    requires = [ "easyanticheat_eos.socket" ];
    unitConfig.ConditionPathExists = "/usr/local/bin/easyanticheat_eos";
    environment = {
      EAC_MODE_SERVICE = "1";
      NIX_LD = pkgs.stdenv.cc.bintools.dynamicLinker;
      NIX_LD_LIBRARY_PATH = lib.makeLibraryPath eacLibraries;
    };
    serviceConfig = {
      ExecStart = "/usr/local/bin/easyanticheat_eos";
      Type = "notify";
      NonBlocking = true;
      TimeoutStartSec = 10;
    };
  };
}
