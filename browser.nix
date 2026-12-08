{ pkgs, ... }:

let
  version = "0.22.7.1";
  upstream = {
    pname = "helium";
    inherit version;
    src = pkgs.fetchurl {
      url = "https://github.com/imputnet/helium-linux/releases/download/${version}/helium-${version}-x86_64.AppImage";
      hash = "sha256-3j75w3LG5p3eQM7SW8eG/z0/HmMDjElBF4wHDYqscD8=";
    };
  };
  contents = pkgs.appimageTools.extract upstream;
  helium = pkgs.appimageTools.wrapType2 (upstream // {
    extraInstallCommands = ''
      install -Dm644 ${contents}/helium.desktop "$out/share/applications/helium.desktop"
      cp -r ${contents}/usr/share/icons "$out/share/"
    '';
  });
in
{
  environment.systemPackages = [ helium ];
  environment.sessionVariables.BROWSER = "helium";
  xdg.mime.defaultApplications = {
    "text/html" = "helium.desktop";
    "application/xhtml+xml" = "helium.desktop";
    "x-scheme-handler/http" = "helium.desktop";
    "x-scheme-handler/https" = "helium.desktop";
  };
}
