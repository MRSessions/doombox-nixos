import { execFile, spawn } from "node:child_process";
import { createInterface } from "node:readline";
import { promisify } from "node:util";

const run = promisify(execFile);
const action = "local.doombox.plasma-volume.output";
const isNiri = (process.env.XDG_CURRENT_DESKTOP ?? "").toLowerCase().split(":").includes("niri");
const noctaliaCommands = {
    increase_volume: "volume-up",
    decrease_volume: "volume-down",
    mute: "volume-mute",
};
// OpenDeck renders the entire encoder face at 200 × 100 before sending it to the deck.
function systemFace(percent, muted) {
    const offline = percent === null;
    const accent = offline ? "#9aabb5" : muted ? "#ff9695" : "#a8ddff";
    const panel = offline ? "#202a33" : muted ? "#3e232c" : "#172b3c";
    const edge = offline ? "#45545e" : muted ? "#75414a" : "#38566b";
    const readout = offline ? "Offline" : muted ? "Muted" : `${percent}%`;
    const size = offline || muted ? 32 : readout.length > 4 ? 36 : 42;
    const amount = Math.min(100, Math.max(0, percent ?? 0));
    const lit = muted || offline ? 0 : 176 * amount / 100;
    const statusMark = offline
        ? '<circle cx="48" cy="58" r="9"/><path d="M44 58h8"/>'
        : muted
            ? '<path d="m41 53 14 14m0-14L41 67"/>'
            : '<path d="M40 52q8 7 0 14m8-21q16 14 0 28"/>';
    const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="200" height="100" viewBox="0 0 200 100">
      <rect width="200" height="100" rx="8" fill="#080d12"/>
      <rect x="1" y="1" width="198" height="98" rx="7" fill="${panel}" stroke="${edge}" stroke-width="2"/>
      <path d="M9 3h36" stroke="${accent}" stroke-width="4"/>
      <text x="12" y="28" font-family="sans-serif" font-size="20" font-weight="650" fill="${accent}">System audio</text>
      <path fill="${accent}" d="M12 52h9l11-10q2-1 2 2v29q0 3-2 2L21 66h-9z"/>
      <g fill="none" stroke="${accent}" stroke-width="3.6" stroke-linecap="round" stroke-linejoin="round">${statusMark}</g>
      <text x="187" y="73" text-anchor="end" font-family="sans-serif" font-size="${size}" font-weight="750" fill="#f1f7fa">${readout}</text>
      <rect x="12" y="84" width="176" height="7" rx="3.5" fill="${edge}"/>
      <rect x="12" y="84" width="${lit}" height="7" rx="3.5" fill="${accent}"/>
    </svg>`;
    return "data:image/svg+xml;base64," + Buffer.from(svg).toString("base64");
}

const argument = (name) => process.argv[process.argv.indexOf(name) + 1];
const socket = new WebSocket(`ws://127.0.0.1:${argument("-port")}`);
const active = new Map();
let refreshTimer;
let refreshInFlight = false;
let refreshPending = false;
let shortcuts = Promise.resolve();
let subscription;
let retryTimer;
let stopped = false;

function publish(context, payload) {
    if (socket.readyState !== WebSocket.OPEN) return;
    const signature = JSON.stringify(payload);
    if (active.get(context) === signature) return;
    socket.send(JSON.stringify({ event: "setFeedback", context, payload }));
    if (active.get(context) === null) console.info("System Audio dial feedback initialized.");
    active.set(context, signature);
}

function scheduleRefresh() {
    clearTimeout(refreshTimer);
    refreshTimer = setTimeout(refresh, 60);
}

async function refresh() {
    if (stopped || active.size === 0) return;
    if (refreshInFlight) {
        refreshPending = true;
        return;
    }

    refreshInFlight = true;
    let percent = null;
    let muted = false;
    try {
        const { stdout } = await run("/run/current-system/sw/bin/wpctl", ["get-volume", "@DEFAULT_AUDIO_SINK@"], { timeout: 2000 });
        const match = /^Volume:\s+(\d+(?:\.\d+)?)\s*(\[MUTED\])?/m.exec(stdout);
        if (match) {
            percent = Math.round(Number(match[1]) * 100);
            muted = Boolean(match[2]);
        }
    } catch {
        // The default can briefly disappear when an output is unplugged.
    } finally {
        refreshInFlight = false;
        if (refreshPending) {
            refreshPending = false;
            scheduleRefresh();
        }
    }

    const payload = { display: systemFace(percent, muted) };
    for (const context of active.keys()) publish(context, payload);
}

function watchAudio() {
    if (stopped) return;
    subscription = spawn("/run/current-system/sw/bin/pactl", ["subscribe"], { stdio: ["ignore", "pipe", "ignore"] });
    const events = createInterface({ input: subscription.stdout });
    events.on("line", (line) => {
        if (/ on (sink|server)(?:\s|$)/.test(line)) scheduleRefresh();
    });
    subscription.on("error", (error) => console.error(error.message));
    subscription.on("close", () => {
        events.close();
        if (stopped) return;
        scheduleRefresh();
        retryTimer = setTimeout(watchAudio, 1000);
    });
}

function press(shortcut, count = 1) {
    shortcuts = shortcuts.then(async () => {
        for (let index = 0; index < count && !stopped; index++) {
            if (isNiri) {
                await run("/run/current-system/sw/bin/noctalia", ["msg", noctaliaCommands[shortcut]], { timeout: 2500 });
            } else {
                await run("/run/current-system/sw/bin/busctl", [
                    "--user", "--timeout=2s", "call", "org.kde.kglobalaccel", "/component/kmix",
                    "org.kde.kglobalaccel.Component", "invokeShortcut", "s", shortcut,
                ], { timeout: 2500 });
            }
        }
        scheduleRefresh();
    }).catch((error) => console.error(`System Audio shortcut failed: ${error.message}`));
}

function stop() {
    stopped = true;
    clearTimeout(refreshTimer);
    clearTimeout(retryTimer);
    subscription?.kill();
}

socket.addEventListener("open", () => {
    socket.send(JSON.stringify({ event: argument("-registerEvent"), uuid: argument("-pluginUUID") }));
    watchAudio();
});
socket.addEventListener("message", ({ data }) => {
    const event = JSON.parse(data);
    if (event.action !== action) return;
    switch (event.event) {
        case "willAppear":
            active.set(event.context, null);
            scheduleRefresh();
            break;
        case "willDisappear":
            active.delete(event.context);
            break;
        case "dialDown":
            press("mute");
            break;
        case "dialRotate": {
            const ticks = event.payload?.ticks;
            if (Number.isInteger(ticks) && ticks !== 0) {
                press(ticks > 0 ? "increase_volume" : "decrease_volume", Math.min(Math.abs(ticks), 30));
            }
            break;
        }
    }
});
socket.addEventListener("close", stop);
socket.addEventListener("error", () => console.error("OpenDeck connection failed."));
process.once("SIGTERM", () => {
    stop();
    socket.close();
});
