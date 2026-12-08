{ lib, pkgs, ... }:
let
  cli = pkgs.antigravity-cli.overrideAttrs {
    version = "1.5.25";
    src = pkgs.fetchurl {
      url = "https://github.com/google-antigravity/antigravity-cli/releases/download/1.5.25/agy_cli_linux_x64.tar.gz";
      hash = "sha256-G0YCi1ecnhTd/zUsql2SGk6ca9gc36k2q0xI7FwhchA=";
    };
  };
  desktopEntry = pkgs.makeDesktopItem {
    name = "antigravity";
    desktopName = "Google Antigravity";
    exec = "antigravity %U";
    icon = "antigravity";
    startupWMClass = "Antigravity";
    categories = [ "Development" ];
    mimeTypes = [ "x-scheme-handler/antigravity" ];
  };
  app = pkgs.stdenvNoCC.mkDerivation {
    pname = "google-antigravity";
    version = "2.33.0";
    src = pkgs.fetchurl {
      url = "https://storage.googleapis.com/antigravity-public/antigravity-hub/2.33.0-4731201358004224/linux-x64/Antigravity.tar.gz";
      hash = "sha256-pzOHsinGsfUoiGBzETPFsm4VM0Dq7ZbYZQMs2KhTUFA=";
    };
    sourceRoot = "Antigravity-x64";
    nativeBuildInputs = with pkgs; [ autoPatchelfHook makeWrapper copyDesktopItems ];
    buildInputs = with pkgs; [
      alsa-lib at-spi2-core cairo cups dbus expat glib gtk3 libgbm
      libx11 libxcb libxcomposite libxdamage libxext libxfixes libxkbcommon
      libxrandr nspr nss pango stdenv.cc.cc.lib systemdLibs
    ];
    runtimeDependencies = with pkgs; [
      libdrm libglvnd libnotify libpulseaudio libsecret vulkan-loader wayland
    ];
    dontBuild = true;
    dontStrip = true;
    desktopItems = [ desktopEntry ];
    installPhase = ''
      runHook preInstall
      mkdir -p "$out/lib/antigravity" "$out/bin"
      cp -a . "$out/lib/antigravity/"
      addAutoPatchelfSearchPath "$out/lib/antigravity"
      install -Dm644 ${./antigravity-assets/antigravity.png} \
        "$out/share/icons/hicolor/512x512/apps/antigravity.png"
      makeWrapper "$out/lib/antigravity/antigravity" "$out/bin/antigravity" \
        --prefix PATH : "${cli}/bin" \
        --set-default CHROME_PATH /run/current-system/sw/bin/helium \
        --set-default CHROME_BIN /run/current-system/sw/bin/helium \
        --prefix XDG_DATA_DIRS : "${pkgs.gsettings-desktop-schemas}/share/gsettings-schemas/${pkgs.gsettings-desktop-schemas.name}:${pkgs.gtk3}/share/gsettings-schemas/${pkgs.gtk3.name}"
      runHook postInstall
    '';
    meta = {
      description = "Google Antigravity desktop app";
      homepage = "https://antigravity.google";
      license = lib.licenses.unfree;
      platforms = [ "x86_64-linux" ];
      mainProgram = "antigravity";
    };
  };
in
{
  environment.systemPackages = [ app cli ];
  xdg.mime.defaultApplications."x-scheme-handler/antigravity" = "antigravity.desktop";
}
