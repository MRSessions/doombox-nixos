{
  description = "Doombox Niri desktop on the spare NVMe";
  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-26.11";
    chaotic.url = "github:chaotic-cx/nyx/nyxpkgs-unstable";
  };
  outputs = { nixpkgs, chaotic, ... }: {
    nixosConfigurations.doombox = nixpkgs.lib.nixosSystem {
      system = "x86_64-linux";
      specialArgs = { inherit chaotic; };
      modules = [ ./configuration.nix ];
    };
  };
}
