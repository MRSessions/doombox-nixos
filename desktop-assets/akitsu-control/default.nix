{ pkgs, ... }:
let
  python = pkgs.python3.withPackages (ps: [ ps.pyside6 ]);
  app = pkgs.runCommand "akitsu-control-0.1.0" { nativeBuildInputs = [ pkgs.makeWrapper ]; } ''
    mkdir -p "$out/share/akitsu-control" "$out/bin" "$out/share/applications"
    cp -r ${./akitsu_control} "$out/share/akitsu-control/akitsu_control"
    makeWrapper ${python}/bin/python "$out/bin/akitsu-control" \
      --prefix PYTHONPATH : "$out/share/akitsu-control" --add-flags "-P -m akitsu_control.app"
    substitute ${./akitsu-control.desktop.in} "$out/share/applications/akitsu-control.desktop" \
      --replace-fail '@APP_DIR@/run.sh' "$out/bin/akitsu-control"
    install -Dm644 ${./akitsu_control/akitsu-control.svg} "$out/share/icons/hicolor/scalable/apps/akitsu-control.svg"
  '';
in {
  environment.systemPackages = [ app ];
  services.udev.packages = [
    (pkgs.writeTextDir "lib/udev/rules.d/70-akitsu-webhid.rules" (builtins.readFile ./70-akitsu-webhid.rules))
  ];
}
