import {
	BrowserQRCodeReader,
	HTMLCanvasElementLuminanceSource,
	type IScannerControls,
} from "@zxing/browser";
import {
	BinaryBitmap,
	ChecksumException,
	FormatException,
	HybridBinarizer,
	NotFoundException,
} from "@zxing/library";

class CardQRCodeReader extends BrowserQRCodeReader {
	override decodeFromCanvas(canvas: HTMLCanvasElement) {
		const source = new HTMLCanvasElementLuminanceSource(canvas);
		try {
			return this.decodeBitmap(new BinaryBitmap(new HybridBinarizer(source)));
		} catch (error) {
			if (
				!(error instanceof NotFoundException) &&
				!(error instanceof FormatException) &&
				!(error instanceof ChecksumException)
			) {
				throw error;
			}
			return this.decodeBitmap(
				new BinaryBitmap(new HybridBinarizer(source.invert())),
			);
		}
	}
}

const el = (id: string) => document.getElementById(id) as HTMLElement;
const input = (id: string) => el(id) as HTMLInputElement;
const player = el("player") as HTMLSelectElement;
const video = document.querySelector("video") as HTMLVideoElement;
const reader = new CardQRCodeReader();
let token = "",
	pending = "",
	state = "ready",
	auto = true,
	active = false,
	busy = false,
	watch = false,
	sequence = 0;
let stream: MediaStream | undefined, controls: IScannerControls | undefined;
function show(message: string) {
	el("status").textContent = message;
}
function render() {
	input("toggle").textContent =
		state === "playing" && !pending ? "Pause" : "Play";
	input("toggle").disabled =
		busy || (!pending && !["playing", "paused"].includes(state));
	for (const name of ["restart", "stop"])
		input(name).disabled =
			busy || !["playing", "paused", "starting"].includes(state);
	input("scan").disabled = busy || !player.value;
	player.disabled = busy;
}
async function request(action: string, extra: Record<string, string> = {}) {
	const res = await fetch("/card-scanner/api", {
		method: "POST",
		credentials: "omit",
		redirect: "error",
		headers: {
			"Content-Type": "application/json",
			Authorization: `Bearer ${token}`,
		},
		body: JSON.stringify({ action, player: player.value, ...extra }),
	});
	if (!res.ok) {
		if (res.status === 403) {
			token = "";
			stopCamera();
			el("pair").hidden = false;
			el("panel").hidden = true;
		}
		const error = await res.json().catch(() => null);
		throw new Error(
			res.status === 403
				? "Pair again or check access"
				: res.status === 429
					? "Wait a minute and try again"
					: typeof error?.status === "string"
						? error.status
						: "Check card, source and speaker",
		);
	}
	return res.json();
}
function failure(e: unknown) {
	watch = false;
	show(
		e instanceof Error && e.constructor === Error
			? e.message
			: "Connection unavailable",
	);
}
el("pair").onsubmit = async (e) => {
	e.preventDefault();
	try {
		token = (
			await request("pair", { code: input("code").value.trim().toLowerCase() })
		).token;
		input("code").value = "";
		const data = await request("players");
		player.replaceChildren();
		for (const [id, name] of Object.entries<string>(data.players))
			player.add(new Option(name, id));
		if (data.default in data.players) player.value = data.default;
		auto = data.auto;
		el("pair").hidden = true;
		el("panel").hidden = false;
		show(
			!player.value
				? "Enable a speaker in Music Assistant and reconnect"
				: !data.configured
					? "Add card mappings in Music Assistant"
					: "Ready",
		);
		render();
	} catch (e) {
		failure(e);
	}
};
function stopCamera() {
	active = false;
	sequence++;
	controls?.stop();
	controls = undefined;
	stream?.getTracks().forEach((t) => {
		t.stop();
	});
	stream = undefined;
	video.srcObject = null;
	el("scan").textContent = "Scan another card";
}
async function command(action: string, url = "") {
	if (busy || !player.value) return;
	stopCamera();
	busy = true;
	watch = false;
	render();
	if (action === "scan") show("Resolving…");
	try {
		const result = await request(action, { url });
		pending = "";
		state = result.status;
		show(state);
		watch = state !== "stopped";
	} catch (e) {
		failure(e);
	} finally {
		busy = false;
		render();
	}
}
function accept(url: string) {
	stopCamera();
	watch = false;
	if (auto) {
		void command("scan", url);
		return;
	}
	pending = url;
	show("Ready · press Play");
	render();
}
el("scan").onclick = async () => {
	if (active) {
		stopCamera();
		show("Ready");
		return;
	}
	watch = false;
	pending = "";
	active = true;
	render();
	const id = ++sequence;
	el("scan").textContent = "Pause scanner";
	show("Scanning…");
	try {
		const camera = await navigator.mediaDevices.getUserMedia({
			video: { facingMode: { ideal: "environment" } },
			audio: false,
		});
		if (id !== sequence) {
			for (const track of camera.getTracks()) track.stop();
			return;
		}
		stream = camera;
		const handle = await reader.decodeFromStream(
			camera,
			video,
			(result, _error, controller) => {
				if (result && id === sequence) {
					controller.stop();
					accept(result.getText());
				}
			},
		);
		if (id === sequence) controls = handle;
		else handle.stop();
	} catch {
		if (id === sequence) {
			stopCamera();
			show("Camera unavailable · use HTTPS or enter a URL");
			document.querySelector("details")?.setAttribute("open", "");
		}
	}
};
el("manual").onsubmit = (e) => {
	e.preventDefault();
	if (!busy) {
		accept(input("url").value);
		input("url").value = "";
	}
};
el("toggle").onclick = () =>
	pending
		? command("scan", pending)
		: command(state === "playing" ? "pause" : "resume");
for (const action of ["restart", "stop"])
	el(action).onclick = () => command(action);
player.onchange = () => {
	stopCamera();
	pending = "";
	watch = false;
	state = "ready";
	show("Ready");
	render();
};
window.addEventListener("pagehide", stopCamera);
document.addEventListener("visibilitychange", () => {
	if (document.hidden && active) {
		stopCamera();
		show("Ready");
	}
});
setInterval(async () => {
	if (!watch || busy || document.hidden) return;
	const id = sequence;
	try {
		const result = await request("status");
		if (id === sequence && watch) {
			state = result.status;
			show(state);
			render();
			if (state === "stopped") watch = false;
		}
	} catch (e) {
		if (id === sequence) failure(e);
	}
}, 2000);
