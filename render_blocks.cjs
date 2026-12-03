#!/usr/bin/env node
"use strict";

// Build-time host for the actual pinned Chisel Portal renderer.
// No browser runtime dependency is added to the published block pages.
const fs = require("node:fs");
const path = require("node:path");
const {chromium} = require(process.env.CHISEL_PLAYWRIGHT || "playwright");
const site = path.resolve(process.argv[2]);
const origin = "https://archive.invalid";
const shell = fs.readFileSync(path.join(site,"index.html"),"utf8");
const scripts = [...shell.matchAll(/<script\b[^>]*\bsrc="([^"]+)"[^>]*><\/script>/gi)]
  .map(m=>m[1]);
const end = scripts.findIndex(s=>s.split("?")[0]==="chisel.portal.js");
if (end < 0) throw Error("Pinned Chisel Portal script missing");
const selected = scripts.slice(0,end+1).filter(s=>!s.startsWith("http") &&
  !s.includes("chisel.version.js"));
const family = scripts.find(s=>s.split("?")[0]==="chisel.bitcoin-family.js");
if (family) selected.push(family);
const styles = [...shell.matchAll(/<style\b[^>]*>([\s\S]*?)<\/style>/gi)]
  .map(m=>m[1]).join("\n");
if (!styles.includes(".portalStreamRow")) throw Error("Pinned Portal CSS missing");
const escape = s=>String(s).replace(/&/g,"&amp;").replace(/</g,"&lt;")
  .replace(/>/g,"&gt;").replace(/"/g,"&quot;");
const rel = (file,target)=>path.relative(path.dirname(file),target).split(path.sep).join("/");
const harness = '<!doctype html><html><head><meta charset="utf-8"></head><body>' +
  selected.map(s=>'<script src="/'+escape(s)+'"></script>').join("") + '</body></html>';
const types = {".js":"application/javascript",".json":"application/json",
  ".css":"text/css",".png":"image/png",".jpg":"image/jpeg",".svg":"image/svg+xml"};
const rowPattern = /<article><h2>[\s\S]*?<\/article>/g;
const rawPattern = /<code><a href="([^"]+)">([0-9a-f]{64})<\/a><\/code>/;
const cssFile = path.join(site,"blocks","chisel-render.css");

async function main() {
  const browser = await chromium.launch({headless:true});
  try {
    const context = await browser.newContext({serviceWorkers:"block",timezoneId:"UTC",locale:"en-US"});
    // Only read the local, prepared publication tree; never contact providers.
    await context.route("**/*",async route=>{
      const u = new URL(route.request().url());
      if (u.origin !== origin || route.request().method() !== "GET") return route.abort();
      if (u.pathname === "/__render") return route.fulfill({contentType:"text/html",body:harness});
      const file = path.resolve(site,"."+decodeURIComponent(u.pathname));
      if (!file.startsWith(site+path.sep) || !fs.existsSync(file) ||
          !fs.statSync(file).isFile()) return route.abort();
      return route.fulfill({path:file,contentType:types[path.extname(file)]||"application/octet-stream"});
    });
    const tab = await context.newPage();
    await tab.goto(origin+"/__render",{waitUntil:"load"});
    await tab.evaluate(()=>{
      if (!window.CHISEL_PORTAL?.renderStreamItem || !window.CHISEL_PORTAL?.extractSummary)
        throw Error("Chisel rendering API unavailable");
    });
    fs.writeFileSync(cssFile,styles + `
/* Static archive: native row styles, without the application shell. */
body{display:block;max-width:72rem;margin:0 auto;padding:1rem;height:auto;overflow:visible}
.archive-transaction{margin:0;padding:.35rem 0;border-top:1px solid #8886}
.archive-transaction .portalStreamItem{margin:0;max-width:100%}
.archive-transaction .portalStreamRow{cursor:default;min-width:0}
.archive-transaction .portalStreamTitle{white-space:normal;overflow-wrap:anywhere}
.archive-source{display:block;font-size:.75rem;overflow-wrap:anywhere;padding:.25rem}
.archive-transaction img{max-width:100%;object-fit:contain}
`);
    const files=[];
    function walk(dir,depth=0) {
      if (depth>3) return;
      for(const entry of fs.readdirSync(dir,{withFileTypes:true})){
        const file=path.join(dir,entry.name);
        if(entry.isDirectory()){
          if(depth===0 && !/^[a-z0-9_-]+$/.test(entry.name)) continue;
          if(depth===0 && ["data","blocks","vendor","fixtures","data-bundled"].includes(entry.name)) continue;
          if(depth>0 && !/^\d+$/.test(entry.name)) continue;
          walk(file,depth+1);
        } else if(depth>=2 && /^(?:index|page-\d+)\.html$/.test(entry.name)) files.push(file);
      }
    }
    walk(site);
    let rendered=0, failed=0;
    const reasons=new Map();
    for(const file of files.sort()){
      let html=fs.readFileSync(file,"utf8");
      const articles=[...html.matchAll(rowPattern)];
      if(!articles.length) continue;
      const replacements=[];
      for(let i=0;i<articles.length;i+=12){
        const batch=articles.slice(i,i+12).map(m=>{
          const raw=m[0].match(rawPattern);
          if(!raw) return null;
          const source=path.resolve(path.dirname(file),raw[1]);
          if(!source.startsWith(path.join(site,"data","transactions")+path.sep) ||
             !fs.existsSync(source) || fs.statSync(source).size>64*1024*1024) return null;
          const parts=path.relative(path.join(site,"data","transactions"),source).split(path.sep);
          return {txid:raw[2],coin:parts[0],chainId:parts[0]==="evm"?parts[1]:"",
            raw:JSON.parse(fs.readFileSync(source,"utf8")),source:"/"+path.relative(site,source).split(path.sep).join("/")};
        });
        const results=await tab.evaluate(async batch=>{
          const api=window.CHISEL_PORTAL;
          const result=[];
          for(const item of batch){
            if(!item){result.push({error:"Source unavailable or exceeds 64 MiB"});continue;}
            try{
              const index={coin:item.coin,ticker:item.coin==="evm"&&item.chainId==="137"?"POL":item.coin.toUpperCase(),chainId:item.chainId};
              const summary=api.extractSummary(item.raw,index);
              const row={key:item.coin+":"+item.chainId+":"+item.txid,txid:item.txid,
                coin:item.coin,index,summary,raw:item.raw,chainId:item.chainId,
                rawSourceUrl:location.origin+item.source,blockTime:summary.blockTime};
              const holder=document.createElement("div");
              const node=api.renderStreamItem(holder,row,{expanded:false});
              // Recover only complete, locally available raster payloads.
              const thumb=node.querySelector(".portalStreamThumb");
              if(item.coin==="bsv" && thumb && !thumb.querySelector("img") && window.CHISEL_BSV_MEDIA){
                const f=window.CHISEL_BSV_MEDIA.files(item.raw).find(f=>f.complete&&!f.encrypted&&
                  /^image\/(jpeg|png|gif|webp|avif|bmp|x-icon)$/.test(f.mime)&&f.data&&f.data.length<=32*1024*1024);
                if(f) try{
                  const bitmap=await createImageBitmap(new Blob([f.data],{type:f.mime}));
                  const scale=Math.min(1,208/bitmap.width,112/bitmap.height);
                  const canvas=document.createElement("canvas");
                  canvas.width=Math.max(1,Math.round(bitmap.width*scale));
                  canvas.height=Math.max(1,Math.round(bitmap.height*scale));
                  canvas.getContext("2d").drawImage(bitmap,0,0,canvas.width,canvas.height);
                  bitmap.close();
                  const img=document.createElement("img");
                  img.className="portalStreamThumbImage";img.alt="Archived embedded image";
                  img.src=canvas.toDataURL("image/png");
                  thumb.classList.remove("isEmpty");thumb.replaceChildren(img);
                }catch(_){}
              }
              for(const c of node.querySelectorAll("canvas")){
                try{const img=document.createElement("img");img.src=c.toDataURL("image/png");img.alt="Chisel graphic";c.replaceWith(img);}
                catch(_){c.remove();}
              }
              // Strip interactive application controls and executable markup.
              node.querySelectorAll("script,iframe,object,embed,form,input,textarea,select,button,video,audio,svg,style,link,meta").forEach(x=>x.remove());
              for(const el of [node,...node.querySelectorAll("*")]){
                for(const a of [...el.attributes]){
                  if(/^on/i.test(a.name)||["srcset","srcdoc","style","action","formaction","poster"].includes(a.name)) el.removeAttribute(a.name);
                }
                if(el.hasAttribute("href")){
                  const u=new URL(el.getAttribute("href"),location.href);
                  if(u.origin===location.origin){
                    // The native compact TXID link points to Chisel's Portal.
                    el.setAttribute("href",u.hash||u.search?"__CHISEL_PORTAL__"+u.search+u.hash:"__ARCHIVE__"+u.pathname);
                  } else if(!/^https?:$/.test(u.protocol)) el.removeAttribute("href");
                }
                if(el.hasAttribute("src")){
                  const v=el.getAttribute("src");
                  if(/^data:image\/(png|jpeg|gif|webp|avif|bmp|x-icon);base64,[a-z0-9+/=]+$/i.test(v)&&v.length<=262144) continue;
                  const u=new URL(v,location.href);
                  if(u.origin===location.origin && u.pathname.startsWith("/data/")) el.setAttribute("src","__ARCHIVE__"+u.pathname);
                  else el.remove();
                }
              }
              result.push({html:node.outerHTML});
            }catch(error){result.push({error:String(error.message||error)});}
          }
          return result;
        },batch);
        for(let j=0;j<results.length;j++){
          const value=results[j], original=articles[i+j][0], item=batch[j];
          if(value.html&&item){
            let native=value.html.replace(/__CHISEL_PORTAL__/g,escape(rel(file,path.join(site,"index.html"))))
              .replace(/__ARCHIVE__\//g,escape(rel(file,site)+"/"));
            const raw=rel(file,path.join(site,item.source.slice(1)));
            replacements.push('<article class="archive-transaction">'+native+
              '<a class="archive-source" href="'+escape(raw)+'">'+item.txid+' · source JSON</a></article>');
            rendered++;
          }else{
            failed++;reasons.set(value.error,(reasons.get(value.error)||0)+1);
            replacements.push(original.replace("<article>","<article><small>Chisel rendering unavailable; source preview follows.</small>"));
          }
        }
      }
      let n=0;
      html=html.replace(rowPattern,()=>replacements[n++]);
      html=html.replace("<style>",'<link rel="stylesheet" href="'+escape(rel(file,cssFile))+'"><style>');
      fs.writeFileSync(file,html);
    }
    console.log("Native Chisel rows:",rendered,"fallbacks:",failed,JSON.stringify([...reasons].slice(0,15)));
    if(!rendered && failed) throw Error("No native Chisel rows rendered; refusing to deploy");
  } finally {await browser.close();}
}
main().catch(error=>{console.error(error);process.exitCode=1;});
