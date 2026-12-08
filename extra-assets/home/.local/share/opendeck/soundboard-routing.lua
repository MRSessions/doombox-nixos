-- Pads play to this sink once. Its playback goes to the desktop's output.
soundboard = LocalModule("libpipewire-module-loopback", [[
  audio.position = [ FL FR ]
  capture.props = {
    media.class = Audio/Sink
    node.name = doomiestdoom_soundboard
    node.description = "DoomiestDoom Soundboard"
    priority.session = 1
  }
  playback.props = {
    node.name = doomiestdoom_soundboard_listen
    node.description = "Soundboard Local Playback"
    media.role = DSP
    node.passive = true
    node.dont-move = true
    state.restore-target = false
  }
]], {})

-- Attach only the soundboard's two monitor ports to the end of the mic chain.
-- Easy Effects and the soundboard can start in either order.
ports = ObjectManager {
  Interest { type = "port", Constraint { "port.alias", "matches", "DoomiestDoom Soundboard:monitor_*" } },
  Interest { type = "port", Constraint { "port.alias", "matches", "Easy Effects Source:input_*" } }
}

local channels = { "FL", "FR" }
local links = {}

local function find_port(alias)
  return ports:lookup { type = "port", Constraint { "port.alias", "=", alias } }
end

local function connect_mic()
  for _, ch in ipairs(channels) do
    local src = find_port("DoomiestDoom Soundboard:monitor_" .. ch)
    local dst = find_port("Easy Effects Source:input_" .. ch)
    local old = links[ch]
    if not src or not dst then
      links[ch] = nil
    elseif not old or old.src ~= src or old.dst ~= dst then
      local link = Link("link-factory", {
        ["link.output.port"] = src["bound-id"],
        ["link.input.port"] = dst["bound-id"],
        ["link.passive"] = true,
        ["object.linger"] = false,
      })
      links[ch] = { src = src, dst = dst, link = link }
      link:activate(Features.ALL, function(_, err)
        if err and links[ch] and links[ch].link == link then
          print("Soundboard mic link: " .. tostring(err))
          links[ch] = nil
          Core.timeout_add(500, function() connect_mic(); return false end)
        end
      end)
    end
  end
end

ports:connect("objects-changed", connect_mic)
ports:activate()
