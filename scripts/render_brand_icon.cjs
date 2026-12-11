#!/usr/bin/env node
"use strict";
const path = require("node:path");

async function main() {
  const [, , source, destination, sharpModule] = process.argv;
  if (!source || !destination || !sharpModule) {
    throw new Error("Usage: render_brand_icon.cjs <logo.svg> <output.png> <sharp-module-path>");
  }
  const sharp = require(path.resolve(sharpModule));
  await sharp(source, { density: 384 })
    .resize(1024, 1024, { fit: "contain" })
    .png()
    .toFile(destination);
  process.stdout.write("Rendered SOE brand icon to " + destination + "\n");
}
main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
