{ lib, pkgs, ... }:
let
  agentBrowser = pkgs.stdenvNoCC.mkDerivation {
    pname = "agent-browser";
    version = "0.27.0";
    src = pkgs.fetchurl {
      url = "https://registry.npmjs.org/agent-browser/-/agent-browser-0.27.0.tgz";
      hash = "sha512-mmHzVsYFVA6nshNNGJzg83aVMgKpf4h98ytY3pvtJB1Cot0ZyA2bfnkbSngGD56Azkj+GlhVH6qx9DfKOVE0yg==";
    };
    nativeBuildInputs = [ pkgs.autoPatchelfHook pkgs.makeWrapper ];
    dontBuild = true;
    dontStrip = true;
    installPhase = ''
      install -Dm755 bin/agent-browser-linux-x64 "$out/bin/agent-browser"
      cp -r skill-data skills "$out/"
      wrapProgram "$out/bin/agent-browser" \
        --set-default AGENT_BROWSER_EXECUTABLE_PATH /run/current-system/sw/bin/helium \
        --set-default AGENT_BROWSER_IDLE_TIMEOUT_MS 600000
    '';
    meta.mainProgram = "agent-browser";
  };
  python = pkgs.python3.withPackages (ps: [ ps.pygobject3 ]);
  openComputerUse = pkgs.stdenvNoCC.mkDerivation {
    pname = "open-computer-use";
    version = "0.3.1";
    src = pkgs.fetchurl {
      url = "https://registry.npmjs.org/open-computer-use/-/open-computer-use-0.3.1.tgz";
      hash = "sha512-q8gsh6Pqme7qiiLiDXWdsr6xs8TTO0zRaW1e8nEIigEg8uwBurPFp8CWbq8mPuLWxk+5lQqk2Tdq9iICj82WZQ==";
    };
    nativeBuildInputs = [ pkgs.makeWrapper ];
    buildInputs = [ pkgs.nodejs ];
    dontBuild = true;
    dontStrip = true;
    installPhase = ''
      root="$out/libexec/open-computer-use"
      mkdir -p "$root/dist/linux" "$out/bin"
      cp -r bin scripts plugins package.json "$root/"
      cp -r dist/linux/amd64 "$root/dist/linux/"
      for command in open-computer-use ocu open-computer-use-mcp open-codex-computer-use-mcp; do
        ln -s "$root/bin/$command" "$out/bin/$command"
      done
      wrapProgram "$root/dist/linux/amd64/open-computer-use" \
        --prefix PATH : "${lib.makeBinPath [ python ]}" \
        --prefix GI_TYPELIB_PATH : "${lib.makeSearchPath "lib/girepository-1.0" [
          pkgs.at-spi2-core pkgs.gtk3 pkgs.glib pkgs.gdk-pixbuf pkgs.pango
          pkgs.harfbuzz pkgs.gobject-introspection pkgs.cairo
        ]}"
    '';
    meta.mainProgram = "open-computer-use";
  };
in
{
  services.gnome.at-spi2-core.enable = true;
  environment.systemPackages = [ agentBrowser openComputerUse ];
}
