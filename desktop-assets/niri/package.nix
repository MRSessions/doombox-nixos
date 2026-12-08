{ pkgs, lib }:

# Local release build of niri-wm/niri 0e0d706c3bb7efec978ae4d16190a1c85755dbea
# with niri-window-cast.patch applied. Keep the compositor and its IPC client together.
pkgs.stdenvNoCC.mkDerivation {
  pname = "niri-doombox";
  version = "26.04-346-g0e0d706c";
  src = ./.;
  nativeBuildInputs = with pkgs; [ xz autoPatchelfHook autoAddDriverRunpath patchelf ];
  buildInputs = with pkgs; [
    glibc stdenv.cc.cc.lib libinput pango cairo glib pipewire libdisplay-info_0_3
    libgbm seatd systemdLibs pixman libxkbcommon libglvnd wayland
  ];
  installPhase = ''
    runHook preInstall
    mkdir -p "$out/bin"
    xz -dc niri.xz > "$out/bin/niri"
    echo '0c7cab203d16cbb66855a57d11cbe6670b1afaf5469163c70697b99b134cdece  niri' | (cd "$out/bin" && sha256sum -c -)
    chmod 755 "$out/bin/niri"
    # Smithay and wayland-sys open these at runtime.
    patchelf --add-needed libEGL.so.1 --add-needed libwayland-client.so.0 "$out/bin/niri"
    install -Dm755 niri-session "$out/bin/niri-session"
    install -Dm644 niri.desktop "$out/share/wayland-sessions/niri.desktop"
    install -Dm644 niri-portals.conf "$out/share/xdg-desktop-portal/niri-portals.conf"
    install -Dm644 niri-shutdown.target "$out/lib/systemd/user/niri-shutdown.target"
    substitute niri.service "$out/lib/systemd/user/niri.service" \
      --replace-fail 'ExecStart=niri --session' "ExecStart=$out/bin/niri --session"
    runHook postInstall
  '';
  doInstallCheck = true;
  installCheckPhase = ''
    runHook preInstallCheck
    "$out/bin/niri" --version
    "$out/bin/niri" validate --config ${../home/.config/niri}/config.kdl
    "$out/bin/niri" msg action --help | grep 'toggle-window-screencast-visibility'
    runHook postInstallCheck
  '';
  passthru.providedSessions = [ "niri" ];
  meta = { platforms = [ "x86_64-linux" ]; license = lib.licenses.gpl3Only; mainProgram = "niri"; };
}
