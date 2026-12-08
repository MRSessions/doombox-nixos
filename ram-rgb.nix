{ pkgs, ... }:
let
  # Generate the detector list from this exact OpenRGB release in the Nix build sandbox.
  detectorConfig = pkgs.runCommand "ram-rgb-detectors.json" {} ''
    test ! -e /sys/bus/i2c/devices
    export HOME="$TMPDIR"
    mkdir config
    ${pkgs.openrgb}/bin/openrgb --config "$PWD/config" --noautoconnect --list-devices >/dev/null
    ${pkgs.jq}/bin/jq -e '
      .Detectors.detectors | select(has("ENE SMBus DRAM")) |
      {Detectors: {detectors: with_entries(.value = (.key == "ENE SMBus DRAM"))},
       ENESMBusSettings: {enable_save: false}}
    ' config/OpenRGB.json > "$out"
  '';
in
{
  boot.kernelModules = [ "i2c-dev" ];
  services.udev.extraRules = ''
    SUBSYSTEM=="i2c-dev", KERNEL=="i2c-[0-9]*", ATTRS{name}=="SMBus I801 adapter at 0000:80:1f.4", SYMLINK+="doombox-ram-i2c", TAG+="systemd", ENV{SYSTEMD_WANTS}+="ram-rgb-green.service"
  '';
  systemd.services.ram-rgb-green = {
    description = "Set both G.Skill RAM sticks to static green";
    serviceConfig = {
      Type = "oneshot";
      RemainAfterExit = true;
      RuntimeDirectory = "ram-rgb-green";
      WorkingDirectory = "/run/ram-rgb-green";
      UMask = "0077";
      DevicePolicy = "closed";
      DeviceAllow = [ "/dev/doombox-ram-i2c rw" ];
      PrivateNetwork = true;
      ProtectHome = true;
      ProtectSystem = "strict";
      TimeoutStartSec = 75;
      ExecStart = "${pkgs.python3}/bin/python3 ${./ram-rgb.py} ${pkgs.openrgb}/bin/openrgb ${detectorConfig}";
    };
  };
}
