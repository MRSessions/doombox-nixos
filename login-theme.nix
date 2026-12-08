{ pkgs, ... }:
let
  themeName = "sddm-astronaut-theme";
  source = pkgs.sddm-astronaut.src;
  wallpaper = ./desktop-assets/home/Pictures/Wallpapers/pixel_sakura_dark.gif;
  theme = pkgs.runCommand "sddm-pixel-sakura-dark" { } ''
    dir="$out/share/sddm/themes/${themeName}"
    mkdir -p "$dir/Themes" "$dir/Backgrounds"
    cp -r ${source}/Main.qml ${source}/Components ${source}/Assets "$dir/"
    install -Dm644 ${source}/Previews/astronaut.png "$dir/Previews/astronaut.png"
    install -m644 ${./login-theme-assets/metadata.desktop} "$dir/metadata.desktop"
    install -m644 ${./login-theme-assets/pixel_sakura_dark.conf} "$dir/Themes/pixel_sakura_dark.conf"
    ln -s ${wallpaper} "$dir/Backgrounds/pixel_sakura_dark.gif"
    install -Dm644 ${source}/Fonts/ARCADECLASSIC.TTF "$out/share/fonts/truetype/ARCADECLASSIC.TTF"
    install -Dm644 ${source}/LICENSE "$out/share/licenses/sddm-astronaut-theme/LICENSE"
  '';
in
{
  environment.systemPackages = [ theme ];
  fonts.packages = [ theme ];
  services.displayManager.sddm = {
    theme = themeName;
    extraPackages = with pkgs.kdePackages; [ qtsvg qtmultimedia qtvirtualkeyboard ];
  };
}
