#!/usr/bin/env node
"use strict";
// Host for shared Chisel browser JavaScript. No npm or duplicate protocol parser.
const fs = require("node:fs"), path = require("node:path"), crypto = require("node:crypto");
const createThumbnail = require("./gallery-thumbnail.cjs");
const root = path.resolve(process.argv[2] || "."), core = path.resolve(process.argv[3] || "core");
for (const name of ["chisel.utxo.wire.js","chisel.bsv.media.js","chisel.portal.payload.js","chisel.transform.js"])
  require(fs.existsSync(path.join(core,"js",name)) ? path.join(core,"js",name) : path.join(core,name));
const api = globalThis.CHISEL_TRANSFORM;
const guardPath = path.join(root,"core/js/chisel.content-guard.js");
if (!fs.existsSync(guardPath)) throw Error("Chisel Content Guard is required before media enrichment");
require(guardPath);
const contentGuard = globalThis.CHISEL_CONTENT_GUARD;
if (!contentGuard || typeof contentGuard.available !== "function") throw Error("Content Guard unavailable");
const catalog = path.join(root,"data/index/portal.index.json");
const galleryDir = path.join(root,"data/gallery");
const retryPath = path.join(galleryDir,"retries.json");
const statusPath = path.join(galleryDir,"status.json");
function readJson(file, fallback) {
  try { return JSON.parse(fs.readFileSync(file,"utf8")); }
  catch(error) { if (error.code === "ENOENT") return fallback; throw error; }
}
function atomicJson(file, value) {
  fs.mkdirSync(path.dirname(file),{recursive:true});
  const tmp=file+"."+process.pid+".tmp";
  fs.writeFileSync(tmp,JSON.stringify(value,null,2)+"\n",{flag:"wx"});
  fs.renameSync(tmp,file);
}
const doc = JSON.parse(fs.readFileSync(catalog,"utf8"));
const coin = process.argv[4] || "mvc";
if (!["mvc","bsv"].includes(coin)) throw Error("Unsupported ledger");
const markerPath=path.join(root,"archive-layout.json");
const markerStat=fs.lstatSync(markerPath,{throwIfNoEntry:false});
let layout="data";
if (markerStat) {
  if (!markerStat.isFile() || markerStat.isSymbolicLink() || markerStat.size>1024) throw Error("Invalid archive layout marker");
  const marker=JSON.parse(fs.readFileSync(markerPath,"utf8"));
  if (Object.keys(marker).length!==2 || marker.schema!=="chisel-archive-layout-v2" || marker.pathBase!=="root") throw Error("Invalid archive layout marker");
  const legacy=path.join(root,"data","transactions");
  const legacyStat=fs.lstatSync(legacy,{throwIfNoEntry:false});
  if (legacyStat && (!legacyStat.isDirectory() || fs.readdirSync(legacy).length)) throw Error("Mixed custody trees");
  layout="root";
}
const custodyDir=path.join(root, ...(layout==="root"?[coin]:["data","transactions",coin]));
const legacyRoute=new RegExp("^transactions/"+coin+"/[a-zA-Z0-9/-]+\\.(?:json|tx)$");
const rootRoute=new RegExp("^"+coin+"/([0-9]{1,9})/([0-9]{1,9})/([a-f0-9]{64})\\.(?:json|tx)$");
function isCustodyRow(row,txid) {
  if (!/^[0-9a-f]{64}$/.test(txid) || typeof row.rawPath!=="string" || (row.archivePathBase||"data")!==layout) return false;
  if (layout==="data") return legacyRoute.test(row.rawPath) && ["/"+txid+".json","/"+txid+".tx"].some(s=>row.rawPath.endsWith(s));
  const m=rootRoute.exec(row.rawPath);
  return !!m && m[1]===String(Math.floor(+m[2]/1000)) && m[2]===String(+m[2]) && m[3]===txid;
}
const ticker = coin === "mvc" ? "SPACE" : "BSV";
const revision = "shared-protocol-v3";
const limit = 32;
const ext = {"image/png":"png","image/jpeg":"jpg","image/gif":"gif","image/webp":"webp"};
let examined=0, images=0, text=0, errors=0, skipped=0;
const createdFiles=[];
const retryLedger=readJson(retryPath,{schema:"chisel-gallery-retries-v1",items:{}});
if (retryLedger.schema!=="chisel-gallery-retries-v1" || !retryLedger.items || typeof retryLedger.items!=="object") throw Error("Invalid gallery retry ledger");
const now=Date.now();
async function main() {
for (const row of doc.transactions) {
  if (row.coin !== coin) continue;
  if (examined + errors >= limit) break;
  if (coin === "bsv" && !String(row.rawPath || "").endsWith(".tx")) continue;
  const old=row.summary||{}, txid=String(row.txid||"");
  const pending=retryLedger.items[txid];
  if (pending && Number(pending.nextAttemptAt)>now) { skipped++; continue; }
  if (!isCustodyRow(row,txid)) {
    errors++;continue;
  }
  // Apply the same generated Content Guard used by the browser and V2
  // custody refresh before opening raw transaction bytes or derived media.
  if (!await contentGuard.available(txid,row.rawPath,old.imageAssetPath||"")) {
    const summary={...old,contentGuard:"unavailable"};
    for (const key of ["imageAssetPath","imageMime","imageBytes","imageAssetId","thumbnailAssetPath","thumbnailMime","thumbnailBytes","thumbnailAssetId"]) delete summary[key];
    row.summary=summary;
    const hasRaster=!!(file && file.complete && file.data && file.data.length===file.bytes && ext[file.mime]);
    if (hasRaster) {
      delete retryLedger.items[txid];
    } else if (!old.imageAssetPath) {
      // Defer records with no raster instead of letting the first 32
      // permanently occupy every enrichment pass. Future runs skip them
      // until their bounded retry time and continue to later records.
      const attempts=Math.min(20,(pending?.attempts||0)+1);
      const delay=Math.min(6*60*60*1000,30*1000*Math.pow(2,attempts-1));
      retryLedger.items[txid]={coin,attempts,nextAttemptAt:now+delay,lastError:"No raster bytes available for thumbnail enrichment"};
    }
    examined++;skipped++;continue;
  }
  // A current transform revision is not proof that image hydration completed.
  // Revisit text-only records and missing/corrupt asset paths on later runs.
  const validAssetPath = value => typeof value === "string" &&
    /^assets\/(?:shared|bsv|mvc)\/[a-f0-9/.-]+\.(?:png|jpg|gif|webp)$/.test(value);
  const validThumbnailPath = value => typeof value === "string" &&
    /^assets\/thumbnails\/[a-f0-9/.-]+\.png$/.test(value);
  if (old.transformRevision===revision && validAssetPath(old.imageAssetPath) &&
    validThumbnailPath(old.thumbnailAssetPath) &&
    fs.existsSync(path.join(root,"data",old.imageAssetPath)) &&
    fs.existsSync(path.join(root,"data",old.thumbnailAssetPath))) {skipped++;continue;}
  try {
    const rawPath=path.join(layout==="root"?root:path.join(root,"data"),row.rawPath);
    if (!rawPath.startsWith(custodyDir+path.sep) || fs.realpathSync(rawPath)!==rawPath) throw Error("Custody path escapes logical root");
    if (fs.statSync(rawPath).size>64*1024*1024) throw Error("raw JSON exceeds reader budget");
    const raw=rawPath.endsWith(".tx")
      ? await globalThis.CHISEL_UTXO_WIRE.decodeTransaction(Uint8Array.from(fs.readFileSync(rawPath)),coin)
      : JSON.parse(fs.readFileSync(rawPath,"utf8"));
    if(raw.txid!==txid || raw.coin!==coin || (!rawPath.endsWith(".tx") && raw.txidVerified!==true)) throw Error("custody identity mismatch");
    const result=api.classifyRecord(raw,coin);
    const summary={...old,coin,ticker,title:result.title||old.title,
      recordKind:result.kind,files:result.files,recordType:result.recordType,transformRevision:revision};
    if (result.text) {summary.opReturnText=result.text;text++;}
    let file=api.thumbnailFile(raw,coin);
    // If the transaction no longer yields raster bytes, reuse only the already
    // published, Content-Guard-approved original asset. Verify its path and
    // digest before generating a missing thumbnail from it.
    if (!file || !file.complete || !file.data || file.data.length!==file.bytes || !ext[file.mime]) {
      const priorPath=old.imageAssetPath, priorMime=old.imageMime;
      if (validAssetPath(priorPath) && ext[priorMime]) {
        const priorFile=path.join(root,"data",priorPath);
        if (fs.existsSync(priorFile) && fs.realpathSync(priorFile)===priorFile) {
          const priorData=fs.readFileSync(priorFile);
          const priorDigest=crypto.createHash("sha256").update(priorData).digest("hex");
          if (old.imageAssetId && priorDigest!==old.imageAssetId) throw Error("existing original asset digest mismatch");
          file={complete:true,data:priorData,mime:priorMime,bytes:priorData.length};
        }
      }
    }
    if(file && file.complete && file.data.length===file.bytes && ext[file.mime]) {
      const digest=crypto.createHash("sha256").update(file.data).digest("hex");
      const relative="assets/shared/"+digest.slice(0,2)+"/"+digest+"."+ext[file.mime];
      const dest=path.join(root,"data",relative);
      fs.mkdirSync(path.dirname(dest),{recursive:true});
      if (fs.existsSync(dest)) {
        if (crypto.createHash("sha256").update(fs.readFileSync(dest)).digest("hex")!==digest) throw Error("existing derived asset mismatch");
      } else { fs.writeFileSync(dest,file.data,{flag:"wx"}); createdFiles.push(dest); }
      const thumbnail = createThumbnail(file.data);
      const thumbnailDigest = crypto.createHash("sha256").update(thumbnail).digest("hex");
      const thumbnailRelative = "assets/thumbnails/"+thumbnailDigest.slice(0,2)+"/"+thumbnailDigest+".png";
      const thumbnailDest = path.join(root,"data",thumbnailRelative);
      fs.mkdirSync(path.dirname(thumbnailDest),{recursive:true});
      if (fs.existsSync(thumbnailDest)) {
        if (crypto.createHash("sha256").update(fs.readFileSync(thumbnailDest)).digest("hex")!==thumbnailDigest) throw Error("existing thumbnail digest mismatch");
      } else { fs.writeFileSync(thumbnailDest,thumbnail,{flag:"wx"}); createdFiles.push(thumbnailDest); }
      Object.assign(summary,{imageAssetPath:relative,imageMime:file.mime,imageBytes:file.bytes,imageAssetId:digest,
        thumbnailAssetPath:thumbnailRelative,thumbnailMime:"image/png",thumbnailBytes:thumbnail.length,thumbnailAssetId:thumbnailDigest});
      images++;
    }
    row.summary=summary;
    delete retryLedger.items[txid];
    examined++;
  } catch(error) {
    errors++;
    const attempts=Math.min(20,(pending?.attempts||0)+1);
    const delay=Math.min(6*60*60*1000,30*1000*Math.pow(2,attempts-1));
    retryLedger.items[txid]={coin,attempts,nextAttemptAt:now+delay,lastError:String(error.message).slice(0,300)};
    console.warn(txid,error.message);
  }
}
console.log(JSON.stringify({examined,images,thumbnails:images,text,skipped,errors,retries:Object.keys(retryLedger.items).length}));
atomicJson(retryPath,retryLedger);
if(errors) {
  for (const file of createdFiles) {
    try { fs.unlinkSync(file); } catch (_) {}
  }
  console.error("Enrichment incomplete; retry ledger saved; catalog remains unchanged.");
  return;
}
// Validate every published derived path before replacing the shared catalog.
for (const row of doc.transactions) {
  const summary=row.summary||{};
  for (const key of ["imageAssetPath","thumbnailAssetPath"]) {
    const value=summary[key];
    if (!value) continue;
    if (typeof value!=="string" || value.startsWith("/") || value.split("/").includes("..")) throw Error("Unsafe derived asset path");
    const file=path.resolve(root,"data",value);
    if (!file.startsWith(path.resolve(root,"data")+path.sep) || !fs.existsSync(file) || !fs.statSync(file).isFile()) throw Error("Missing derived asset: "+key);
    const expected=key==="imageAssetPath"?summary.imageAssetId:summary.thumbnailAssetId;
    if (expected && crypto.createHash("sha256").update(fs.readFileSync(file)).digest("hex")!==expected) throw Error("Derived asset digest mismatch: "+key);
  }
}
atomicJson(catalog,doc);
// BSV's authoritative scanner cursor is named verified-forward.json;
// MVC's cursor is forward.json. Never publish a zero height just because
// a chain uses a different checkpoint filename.
const coverageNames=coin==="bsv"?["verified-forward.json","forward.json"]:["forward.json","verified-forward.json"];
let coverage={};
for (const name of coverageNames) {
  const candidate=path.join(root,"data/coverage",coin,name);
  if (fs.existsSync(candidate)) { coverage=readJson(candidate,{}); break; }
}
const status=readJson(statusPath,{schema:"chisel-gallery-status-v1",chains:{}});
status.schema="chisel-gallery-status-v1";
status.chains=status.chains||{};
status.chains[coin]={indexedHeight:Number(coverage.lastCompleteHeight||0),updatedAt:new Date().toISOString()};
const imageRows=doc.transactions.filter(row=>row.summary&&row.summary.imageAssetPath);
const byChain={};
for (const chain of ["bsv","mvc"]) byChain[chain]=doc.transactions.filter(row=>
  row.coin===chain && row.summary && row.summary.imageAssetPath).length;
const uniqueAssets=new Set(imageRows.map(row=>row.summary.imageAssetId||row.summary.imageAssetPath));
status.imageCount=imageRows.length; // retain the existing field's row-count meaning
status.imageCounts={records:imageRows.length,uniqueAssets:uniqueAssets.size,byChain};
const thumbnailRows=doc.transactions.filter(row=>row.summary&&row.summary.thumbnailAssetPath);
const uniqueThumbnails=new Set(thumbnailRows.map(row=>row.summary.thumbnailAssetId||row.summary.thumbnailAssetPath));
status.thumbnailCounts={records:thumbnailRows.length,uniqueAssets:uniqueThumbnails.size};
status.lastSuccessfulUpdate=new Date().toISOString();
atomicJson(statusPath,status);

}
main().catch(error=>{console.error(error);process.exitCode=1;});
