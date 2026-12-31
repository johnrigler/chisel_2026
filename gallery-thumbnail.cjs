"use strict";
const {spawnSync} = require("node:child_process");

module.exports = function createThumbnail(data) {
    const length = data && (Number.isSafeInteger(data.length) ? data.length : data.byteLength);
    const supported = Buffer.isBuffer(data) || ArrayBuffer.isView(data) ||
        data instanceof ArrayBuffer || Array.isArray(data) ||
        (data && Number.isSafeInteger(data.length));
    if (!supported || !Number.isSafeInteger(length) || length === 0 || length > 32 * 1024 * 1024) {
        throw new Error("Invalid thumbnail source bytes (" + Object.prototype.toString.call(data) + ")");
    }
    const source = ArrayBuffer.isView(data)
        ? Buffer.from(data.buffer, data.byteOffset, data.byteLength)
        : Buffer.from(data);
    const result = spawnSync("convert", [
        "-", "-auto-orient", "-thumbnail", "208x112>", "-strip", "png:-"
    ], {
        input: source,
        encoding: null,
        maxBuffer: 8 * 1024 * 1024,
        timeout: 10000
    });
    if (result.error) throw result.error;
    if (result.status !== 0) {
        throw new Error(String(result.stderr || "ImageMagick thumbnail conversion failed").toString().slice(0, 300));
    }
    const output = result.stdout;
    const signature = Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]);
    if (!Buffer.isBuffer(output) || output.length < 33 || !output.subarray(0, 8).equals(signature)) {
        throw new Error("Thumbnail output is not a valid PNG");
    }
    const width = output.readUInt32BE(16);
    const height = output.readUInt32BE(20);
    if (!width || !height || width > 208 || height > 112) {
        throw new Error("Thumbnail dimensions exceed policy");
    }
    return output;
};
