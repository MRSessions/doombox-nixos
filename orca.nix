{ pkgs, ... }:
let
  version = "1.4.291";
  contents = pkgs.appimageTools.extract {
    pname = "stably-orca";
    inherit version;
    src = pkgs.fetchurl {
      url = "https://github.com/stablyai/orca/releases/download/v${version}/orca-linux.AppImage";
      hash = "sha256-Mm0hrACwVc3hQqeTqCDo6aLSWkr7QtYadHkWZBeyu5s=";
    };
    postExtract = ''
      # Orca can register its bundled CLI as a symlink in ~/.local/bin. Route
      # such calls through our FHS environment when run from an outside shell.
      substituteInPlace "$out/resources/bin/orca-ide" --replace-fail 'set -euo pipefail' \
        'set -euo pipefail
        if [[ -z "''${ORCA_NIX_RUNTIME:-}" ]]; then
          exec /run/current-system/sw/bin/orca-ide "$@"
        fi'
    '';
  };
  dispatch = pkgs.writeShellScript "start-stably-orca" ''
    export ORCA_NIX_RUNTIME=1
    export LD_LIBRARY_PATH="${contents}/usr/lib''${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
    if [[ "''${1:-}" == --run-bundled-orca-cli ]]; then
      shift
      exec "${contents}/resources/bin/orca-ide" "$@"
    fi
    exec "${contents}/orca-ide" "$@"
  '';
  desktop = pkgs.buildFHSEnv (pkgs.appimageTools.defaultFhsEnvArgs // {
    pname = "stably-orca";
    inherit version;
    runScript = dispatch;
    extraInstallCommands = ''
      mkdir -p "$out/share/applications"
      substitute ${contents}/orca-ide.desktop "$out/share/applications/orca-ide.desktop" \
        --replace-fail "Exec=AppRun %U" "Exec=$out/bin/stably-orca %U"
      cp -r ${contents}/usr/share/icons "$out/share/"
    '';
  });
  cli = pkgs.writeShellScriptBin "orca-ide" ''
    exec ${desktop}/bin/stably-orca --run-bundled-orca-cli "$@"
  '';
in
{
  environment.systemPackages = [ desktop cli ];
  xdg.mime.defaultApplications."x-scheme-handler/orca" = "orca-ide.desktop";
}
