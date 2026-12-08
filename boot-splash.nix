{ config, pkgs, ... }:
let
  name = "nixos-sakura";
  spinner = "${config.boot.plymouth.package}/share/plymouth/themes/spinner";
  snowflake = "${pkgs.nixos-icons}/share/icons/hicolor/scalable/apps/nix-snowflake.svg";
  theme = pkgs.runCommand "plymouth-theme-${name}" {
    nativeBuildInputs = [ pkgs.librsvg pkgs.imagemagick ];
  } ''
    dir="$out/share/plymouth/themes/${name}"
    mkdir -p "$dir"
    cp ${spinner}/*.png "$dir/"
    chmod u+w "$dir"/*.png

    # Celestial Fox's violet and ice-blue palette, with a narrow gold highlight.
    sed -e 's/#415e9a/#8866b9/g; s/#4a6baf/#b184e7/g; s/#5277c3/#c59afa/g' \
        -e 's/#699ad7/#83cde8/g; s/#7eb1dd/#a6e3ff/g; s/#7ebae4/#f1cb78/g' \
        -e '/stop-color:#a6e3ff/a\      <stop offset="0.84" style="stop-color:#ebeafa;stop-opacity:1" />' \
        ${snowflake} > snowflake.svg
    rsvg-convert -w 144 -h 144 snowflake.svg > "$dir/watermark.png"
    for frame in "$dir"/throbber-*.png; do
      magick "$frame" -channel RGB -fill '#ea79a5' -colorize 100 +channel "PNG32:$frame"
    done

    sed -e "s|^ImageDir=.*|ImageDir=$dir|" \
        -e 's/^WatermarkVerticalAlignment=.*/WatermarkVerticalAlignment=.45/' \
        -e 's/^VerticalAlignment=.*/VerticalAlignment=.65/' \
        -e 's/^BackgroundStartColor=.*/BackgroundStartColor=0x10162a/' \
        -e 's/^BackgroundEndColor=.*/BackgroundEndColor=0x080c17/' \
        "${spinner}/spinner.plymouth" > "$dir/${name}.plymouth"
  '';
in
{
  boot.plymouth = {
    enable = true;
    theme = name;
    themePackages = [ theme ];
    extraConfig = "UseSimpledrm=1";
  };
  boot.kernelParams = [ "quiet" ];
  boot.consoleLogLevel = 3;
}
