{ pkgs, lib, ... }:
let
  assets = ./extra-assets;
  pythonEnv = pkgs.python3.withPackages (ps: [ ps.aiohttp ps.pygobject3 ps.pycairo ps.evdev ]);
  python = pkgs.writeShellScript "streaming-python" ''
    export GI_TYPELIB_PATH="${lib.makeSearchPath "lib/girepository-1.0" (map lib.getLib [ pkgs.gobject-introspection pkgs.glib pkgs.pango pkgs.harfbuzz pkgs.at-spi2-core pkgs.cairo ])}''${GI_TYPELIB_PATH:+:$GI_TYPELIB_PATH}"
    exec ${pythonEnv}/bin/python3 "$@"
  '';
  opendeckDeb = pkgs.fetchurl {
    url = "https://github.com/nekename/OpenDeck/releases/download/v2.14.3/opendeck_2.14.3_amd64.deb";
    hash = "sha256-Q2A2Qk05ztc1EFdSDFZGaejcGvbQHHL6F2PHshpSjXw=";
  };
  deckContents = pkgs.runCommand "opendeck-vendor-2.14.3" { nativeBuildInputs = [ pkgs.dpkg ]; } ''
    dpkg-deb -x ${opendeckDeb} "$out"
  '';
  opendeck = pkgs.buildFHSEnv {
    pname = "opendeck";
    version = "2.14.3";
    targetPkgs = p: with p; [
      gtk3 webkitgtk_4_1 openssl libayatana-appindicator nodejs hidapi shared-mime-info
      adwaita-icon-theme glib libxcb libxkbcommon dbus systemdLibs pango cairo gdk-pixbuf fontconfig
      stdenv.cc.cc.lib libsoup_3
    ];
    extraBwrapArgs = [
      "--dir /etc/doombox-streaming"
      "--ro-bind ${python} /etc/doombox-streaming/python"
      "--ro-bind ${blackScreen} /etc/doombox-streaming/black-screen"
    ];
    runScript = "${deckContents}/usr/bin/opendeck";
    profile = ''
      export XDG_DATA_DIRS="/usr/share:''${XDG_DATA_DIRS:-/run/current-system/sw/share}"
      export APPDIR=${deckContents}
    '';
    extraInstallCommands = ''
      install -Dm644 ${deckContents}/usr/share/applications/opendeck.desktop "$out/share/applications/opendeck.desktop"
      cp -r ${deckContents}/usr/share/icons "$out/share/"
    '';
  };
  blackScreen = pkgs.runCommand "soomfon-black-screen-niri" { nativeBuildInputs = [ pkgs.patchelf ]; } ''
    install -m755 ${assets}/soomfon-black-screen-niri "$out"
    patchelf --set-interpreter "$(cat ${pkgs.stdenv.cc}/nix-support/dynamic-linker)" \
      --set-rpath "${lib.makeLibraryPath (with pkgs; [ gtk4 pango harfbuzz gdk-pixbuf cairo vulkan-loader graphene glib wayland glibc ])}" "$out"
  '';
  pulseTools = pkgs.runCommand "soundboard-pulse-tools" {} ''
    mkdir -p "$out/bin"
    ln -s ${pkgs.pulseaudio}/bin/{pactl,paplay} "$out/bin/"
  '';
  userOnly = { ConditionUser = "doomiestdoom"; };
  desktopService = description: command: {
    inherit description;
    after = [ "streaming-config.service" "graphical-session-pre.target" ];
    requires = [ "streaming-config.service" ];
    wantedBy = [ "graphical-session.target" ];
    partOf = [ "graphical-session.target" ];
    unitConfig = userOnly;
    serviceConfig = { ExecStart = command; Restart = "on-failure"; RestartSec = 3; };
  };
in
{
  programs.obs-studio.enable = true;
  environment.systemPackages = with pkgs; [
    opendeck easyeffects scrcpy android-tools pulseTools wireplumber pavucontrol jq gtk3 glib libnotify
    kdePackages.plasma-systemmonitor nodejs
  ];
  environment.etc."doombox-streaming/python".source = python;
  environment.etc."doombox-streaming/black-screen".source = blackScreen;
  services.udev.packages = [
    (pkgs.writeTextDir "lib/udev/rules.d/40-doombox-soomfon.rules" (builtins.readFile (assets + "/40-opendeck-soomfon-cn003.rules")))
    (pkgs.writeTextDir "lib/udev/rules.d/50-doombox-adb.rules" ''
      SUBSYSTEM=="usb", ATTR{idVendor}=="18d1", ATTR{idProduct}=="4ee2", MODE="0660", TAG+="uaccess"
    '')
  ];

  systemd.user.services = {
    streaming-config = {
      description = "Install initial Doombox audio presets and controller profiles";
      wantedBy = [ "default.target" ];
      before = [ "wireplumber.service" ];
      unitConfig = userOnly;
      serviceConfig = { Type = "oneshot"; RemainAfterExit = true; UMask = "0077"; };
      script = ''
        ${pkgs.rsync}/bin/rsync -r --ignore-existing --chmod=Du=rwx,Dgo=,Fu=rwX,Fgo= \
          ${assets}/home/ "$HOME/"
        if [ ! -e "$HOME/.local/bin/soomfon-black-screen-niri" ]; then
          ln -s /etc/doombox-streaming/black-screen "$HOME/.local/bin/soomfon-black-screen-niri"
        fi
      '';
    };
    doombox-easyeffects = desktopService "Easy Effects microphone processing" "${pkgs.easyeffects}/bin/easyeffects --hide-window --service-mode";
    opendeck = desktopService "SOOMFON controller" "${opendeck}/bin/opendeck --hide";
    fiio-usb-autostart = desktopService "Watch for the authorized FiiO M21 USB connection" "%h/.local/bin/fiio-usb-watch";
    fiio-now-playing = desktopService "Local FiiO now-playing overlay for OBS" "${python} %h/.local/share/fiio-now-playing/serve.py";
    fiio-mpris = (desktopService "FiiO M21 media information over MPRIS" "${python} %h/.local/share/fiio-now-playing/mpris.py") // {
      after = [ "fiio-now-playing.service" "streaming-config.service" ];
    };
    soundboard-routing = (desktopService "Route soundboard pads to speakers and the Easy Effects microphone"
      "${pkgs.wireplumber}/bin/wpexec %h/.local/share/opendeck/soundboard-routing.lua") // {
      after = [ "streaming-config.service" "pipewire.service" "wireplumber.service" ];
      wants = [ "pipewire.socket" "wireplumber.service" ];
    };
  };
}
