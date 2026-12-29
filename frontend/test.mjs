import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { chromium } from "playwright";
import qr from "qrcode-generator";

const browser = await chromium.launch({
	executablePath: process.env.CHROMIUM_PATH,
});
try {
	const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
	page.setDefaultTimeout(5000);
	const html = await readFile("../card_scanner/index.html", "utf8");
	const calls = [];
	const errors = [];
	let auto = true;
	let scanError = false;
	page.on("pageerror", (e) => errors.push(e.message));
	await page.route("**/*", (route) => {
		const req = route.request();
		if (req.url() === "https://scanner.test/card-scanner")
			return route.fulfill({ contentType: "text/html", body: html });
		assert.equal(req.url(), "https://scanner.test/card-scanner/api");
		const data = req.postDataJSON();
		calls.push(data);
		if (scanError && data.action === "scan")
			return route.fulfill({
				status: 503,
				json: { status: "Music Assistant could not start playback on this speaker" },
			});
		return route.fulfill({
			json: {
				pair: { token: "fixture" },
				players: { players: { speaker: "Office" }, auto, configured: true },
				pause: { status: "paused" },
				stop: { status: "stopped" },
			}[data.action] ?? { status: "playing" },
		});
	});
	const url = "https://www.hitstergame.com/nl/Test/0001";
	const code = qr(0, "M");
	code.addData(url);
	code.make();
	const connect = async () => {
		await page.goto("https://scanner.test/card-scanner");
		await page.fill("#code", "0123456789");
		await page.click("form button");
		await page.waitForSelector("#scan");
	};
	await connect();
	await page.evaluate(() => {
		navigator.mediaDevices.getUserMedia = async () => {
			throw new DOMException("Denied");
		};
	});
	await page.click("#scan");
	await page.fill("#url", url.replace("https://", ""));
	await page.click("#manual button");
	await page.waitForSelector("text=playing");
	assert.equal(calls.find((x) => x.action === "scan").url, url.replace("https://", ""));
	for (const id of ["toggle", "toggle", "restart", "stop"])
		await page.click(`#${id}`);
	assert.deepEqual(
		calls.map((x) => x.action).filter((x) => x !== "status"),
		["pair", "players", "scan", "pause", "resume", "restart", "stop"],
	);
	auto = false;
	await connect();
	await page.evaluate(async (src) => {
		const img = new Image();
		img.src = src;
		await img.decode();
		const canvas = document.createElement("canvas");
		canvas.width = canvas.height = img.width;
		const ctx = canvas.getContext("2d");
		navigator.mediaDevices.getUserMedia = async () => {
			const stream = canvas.captureStream(10);
			const timer = setInterval(() => {
				ctx.filter = window.invertedQR ? "invert(1)" : "none";
				ctx.drawImage(img, 0, 0);
			}, 100);
			window.camera = stream;
			stream.getVideoTracks()[0].onended = () => clearInterval(timer);
			return stream;
		};
	}, code.createDataURL(8));
	for (let n = 2; n <= 3; n++) {
		await page.evaluate((inverted) => {
			window.invertedQR = inverted;
		}, n === 3);
		await page.click("#scan");
		await page.waitForSelector("text=Ready · press Play");
		assert.equal(await page.evaluate(() => window.camera.active), false);
		assert.equal(calls.filter((x) => x.action === "scan").length, n - 1);
		await page.click("#toggle");
		await page.waitForSelector("text=playing");
		assert.equal(calls.filter((x) => x.action === "scan").length, n);
		assert.equal(calls.at(-1).url, url);
	}
	scanError = true;
	auto = true;
	await connect();
	await page.locator("summary").click();
	await page.fill("#url", url);
	await page.click("#manual button");
	await page
		.getByText("Music Assistant could not start playback on this speaker", { exact: true })
		.waitFor();
	assert.deepEqual(errors, []);
} finally {
	await browser.close();
}
