const fs = require("node:fs");
const path = require("node:path");
const { createWorker } = require("tesseract.js");
const english = require("@tesseract.js-data/eng");

async function main() {
  const images = JSON.parse(fs.readFileSync(0, "utf8"));
  const worker = await createWorker("eng", 1, {
    langPath: path.join(path.dirname(english.langPath), "4.0.0_best_int"),
    gzip: true,
    cacheMethod: "none",
    logger: () => {},
  });
  try {
    await worker.setParameters({ tessedit_pageseg_mode: "6" });
    const results = Object.create(null);
    for (const { id, image } of images) {
      try {
        const { data } = await worker.recognize(Buffer.from(image, "base64"), {}, { tsv: true });
        results[id] = { tsv: data.tsv };
      } catch {
        results[id] = {};
      }
    }
    process.stdout.write(JSON.stringify(results));
  } finally {
    await worker.terminate();
  }
}

main().catch(error => {
  console.error(error.message);
  process.exit(1);
});
