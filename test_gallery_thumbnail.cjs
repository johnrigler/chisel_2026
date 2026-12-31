"use strict";
const assert = require("node:assert/strict");
const test = require("node:test");
const createThumbnail = require("./gallery-thumbnail.cjs");

test("creates a bounded PNG thumbnail from a synthetic raster", () => {
    const source = Buffer.concat([
        Buffer.from("P6\n2 1\n255\n", "ascii"),
        Buffer.from([255, 0, 0, 0, 255, 0])
    ]);
    const thumbnail = createThumbnail(source);
    assert.equal(thumbnail.subarray(0, 8).toString("hex"), "89504e470d0a1a0a");
    assert.ok(thumbnail.readUInt32BE(16) <= 208);
    assert.ok(thumbnail.readUInt32BE(20) <= 112);
});

test("rejects invalid and oversized source data", () => {
    assert.throws(() => createThumbnail(Buffer.alloc(0)), /Invalid thumbnail source/);
    assert.throws(() => createThumbnail(Buffer.alloc(32 * 1024 * 1024 + 1)), /Invalid thumbnail source/);
});

test("accepts Uint8Array payloads from the shared Chisel transform", () => {
    const source = new Uint8Array(Buffer.concat([
        Buffer.from("P6\\n1 1\\n255\\n", "ascii"),
        Buffer.from([12, 34, 56])
    ]));
    const thumbnail = createThumbnail(source);
    assert.equal(thumbnail.subarray(0, 8).toString("hex"), "89504e470d0a1a0a");
});

test("accepts ArrayBuffer payloads", () => {
    const source = Buffer.concat([
        Buffer.from("P6\\n1 1\\n255\\n", "ascii"),
        Buffer.from([90, 80, 70])
    ]);
    const thumbnail = createThumbnail(source.buffer.slice(
        source.byteOffset, source.byteOffset + source.byteLength
    ));
    assert.equal(thumbnail.subarray(0, 8).toString("hex"), "89504e470d0a1a0a");
});
