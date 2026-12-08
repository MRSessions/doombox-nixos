{ lib, pkgs }:
let
  version = "0.130.0+ge0f031e";
  image = pkgs.fetchurl {
    name = "EpicGamesLauncher-x86_64.AppImage";
    url = "https://content-download-egs.distro.on.epicgames.com/Builds/EGLv2/0.130.0%2Bge0f031e/Linux/EpicGamesLauncher-x86_64.AppImage";
    hash = "sha256-90JImWtCgARa4uLMTEXJhZRioAm7LFW39KMuJ3DqYT4=";
  };
  contents = pkgs.appimageTools.extract { pname = "epic-games-launcher"; inherit version; src = image; };
  fhs = pkgs.appimageTools.defaultFhsEnvArgs;
  runtime = pkgs.buildFHSEnv (fhs // {
    pname = "epic-launcher-runtime";
    inherit version;
    targetPkgs = p: fhs.targetPkgs p ++ [ p.python3 p.gnutls p.shared-mime-info ];
    runScript = pkgs.writeShellScript "run-epic-appimage" ''exec "$@"'';
  });
  launch = pkgs.writeShellScriptBin "epic-games-launcher" ''
    set -eu
    umask 077
    dir="''${XDG_DATA_HOME:-$HOME/.local/share}/epic-launcher-bin"
    image="$dir/EpicGamesLauncher-x86_64.AppImage"
    ${pkgs.coreutils}/bin/mkdir -p "$dir/tmp"
    (
      ${pkgs.util-linux}/bin/flock -x 9
      if [ ! -f "$image" ]; then
        staged=$(${pkgs.coreutils}/bin/mktemp "$dir/.install-XXXXXXXX")
        trap '${pkgs.coreutils}/bin/rm -f "$staged"' EXIT
        ${pkgs.coreutils}/bin/install -m700 ${image} "$staged"
        ${pkgs.coreutils}/bin/mv -T "$staged" "$image"
      fi
    ) 9>"$dir/.install.lock"

    # Epic replaces the original AppImage atomically and reexecutes it after applying updates.
    export TMPDIR="$dir/tmp"
    export APPIMAGE_EXTRACT_AND_RUN=1
    exec ${runtime}/bin/epic-launcher-runtime "$image" "$@"
  '';
in
pkgs.symlinkJoin {
  name = "epic-games-launcher-${version}";
  paths = [ launch ];
  postBuild = ''
    install -Dm644 ${contents}/epic-games-launcher.desktop "$out/share/applications/epic-games-launcher.desktop"
    substituteInPlace "$out/share/applications/epic-games-launcher.desktop" \
      --replace-fail "Exec=EpicGamesLauncher" "Exec=epic-games-launcher"
    cp -r ${contents}/usr/share/icons "$out/share/"
  '';
  meta = { mainProgram = "epic-games-launcher"; platforms = [ "x86_64-linux" ]; license = lib.licenses.unfree; };
}
