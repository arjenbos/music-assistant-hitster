import { readFile, writeFile } from "node:fs/promises";
import { build } from "esbuild";
const { outputFiles } = await build({
	entryPoints: ["app.ts"],
	bundle: true,
	minify: true,
	write: false,
	target: "safari15",
	supported: { "template-literal": false },
	charset: "ascii",
});
const html = await readFile("shell.html", "utf8");
const license = await readFile("node_modules/@zxing/browser/LICENSE", "utf8");
await writeFile(
	"../card_scanner/index.html",
	html.replace(
		"<!--bundle-->",
		() =>
			`<!-- ZXing library Apache-2.0. ZXing browser: ${license} --><script>${outputFiles[0].text}</script>`,
	),
);
