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
const end = scripts.findIndex(s=>path.basename(s.split("?")[0])==="chisel.portal.js");
if (end < 0) throw Error("Pinned Chisel Portal script missing");
const selected = scripts.slice(0,end+1).filter(s=>!s.startsWith("http") &&
  !s.includes("chisel.version.js"));
const family = scripts.find(s=>path.basename(s.split("?")[0])==="chisel.bitcoin-family.js");
if (family) selected.push(family);
const styles = [...shell.matchAll(/<style\b[^>]*>([\s\S]*?)<\/style>/gi)]
  .map(m=>m[1]).join("\n") + "\n" +
  fs.readFileSync(path.join(site,"chisel.portal.mobile.css"),"utf8");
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
    // Exercise the same public API used by interactive Portal rows.
    // This is representative decoded data, not a claim about a real TXID.
    await tab.evaluate(()=>{
      const api=window.CHISEL_PORTAL;
      const yaml="--- register hashtag x.com\n  targets:\n    - DBxYoUTUBE\n  url: https://example.com/post\n";
      const txid="9".repeat(64);
      const raw={coin:"evm",chainId:137,hash:"0x"+txid,
        tx:{hash:"0x"+txid,blockNumber:98175019,timeStamp:1795987200},
        decoded:{kind:"chisel.logRecord",message:yaml}};
      const index={coin:"evm",ticker:"POL",chainId:"137",contractName:"mogwai"};
      const row={key:"evmChisel:"+txid,coin:"evm",sourceId:"evmChisel",txid,
        index,raw,summary:api.extractSummary(raw,index)};
      function assertYaml(holder, label) {
        const blocks=holder.querySelectorAll("pre[data-format=yaml]");
        if(blocks.length!==1)throw Error(label+": expected exactly one YAML pre; got "+blocks.length);
        if(!blocks[0].textContent.startsWith(yaml))
          throw Error(label+": YAML whitespace changed");
        if(blocks[0].querySelectorAll("a").length!==1 ||
           blocks[0].querySelector("a").textContent!=="https://example.com/post")
          throw Error(label+": only the URL should be linked");
        if(holder.querySelector(".portalEvmMediaThumb"))throw Error(label+": spurious media preview");
      }
      const holder=document.createElement("div");
      const node=api.renderStreamItem(holder,row,{expanded:false});
      assertYaml(holder,"collapsed");
      if(node.querySelector(".portalStreamCoin")?.textContent!=="POL")
        throw Error("Polygon label regression");
      if(node.querySelector(".portalStreamTitle"))throw Error("YAML in ordinary stream title");
      api.renderStreamItem(null,row,{item:node,expanded:true});
      assertYaml(holder,"expanded");
      api.renderStreamItem(null,row,{item:node,expanded:false});
      assertYaml(holder,"collapsed again");
      const record=document.createElement("div");
      api.appendPortalInlineDetails(record,row,{recordPage:true});
      assertYaml(record,"record page");

      // Literal multiline text is not YAML. Test both native ledger carriers.
      const bash="function example() {\n    printf '%s\\n' \"$1\"\n\n    return 0\n}\n";
      const utf8 = new TextEncoder().encode(bash);
      const hex = Array.from(utf8,b=>b.toString(16).padStart(2,"0")).join("");
      const fixtures=[
        {coin:"evm",chainId:"137",sourceId:"evmChisel",raw:{coin:"evm",chainId:137,
          hash:"0x"+"8".repeat(64),decoded:{kind:"chisel.logRecord",message:bash},
          tx:{hash:"0x"+"8".repeat(64),blockNumber:98175019,timeStamp:1795987200}}},
        {coin:"litecoin",chainId:"",sourceId:"litecoin",raw:{txid:"7".repeat(64),
          time:1795987200,vout:[{n:0,value:0,scriptPubKey:{hex:"6a4c"+utf8.length.toString(16).padStart(2,"0")+hex}}]}}
      ];
      for (const fixture of fixtures) {
        const id=String(fixture.raw.txid||fixture.raw.hash).replace(/^0x/,"");
        const ix={coin:fixture.coin,ticker:fixture.coin==="evm"?"POL":"LTC",chainId:fixture.chainId};
        const row={key:fixture.sourceId+":"+id,txid:id,coin:fixture.coin,sourceId:fixture.sourceId,
          raw:fixture.raw,index:ix,summary:api.extractSummary(fixture.raw,ix)};
        const target=document.createElement("div");
        function assertCode(container) {
          const pre=container.querySelectorAll("pre[data-format=text]");
          if(pre.length!==1 || pre[0].textContent!==bash)
            throw Error(fixture.coin+": multiline payload lost or changed");
          if(container.querySelector("pre[data-format=yaml]"))throw Error("Bash incorrectly labelled YAML");
        }
        const node=api.renderStreamItem(target,row,{expanded:false});
        assertCode(target);
        api.renderStreamItem(null,row,{item:node,expanded:true});
        assertCode(target);
        api.renderStreamItem(null,row,{item:node,expanded:false});
        assertCode(target);
        const record=document.createElement("div");
        api.appendPortalInlineDetails(record,row,{recordPage:true});
        assertCode(record);
      }
    });
    console.log("YAML and literal multiline contract passed: collapse, expand, collapse again, record page");
    if(process.argv.includes("--check-only"))return;
    fs.writeFileSync(cssFile,styles + `
/* Static archive: native row styles, without the application shell. */
body{display:block;max-width:72rem;margin:0 auto;padding:1rem;height:auto;overflow:visible}
.archive-transaction{margin:0;padding:.35rem 0;border-top:1px solid #8886}
.archive-transaction .portalStreamItem{margin:0;max-width:100%}
/* Serialized rows no longer have the live expand button. Use named
   areas so removing controls cannot shift content into a metadata column. */
.archive-transaction .portalStreamItem .portalStreamRow{
  display:grid;grid-template-columns:104px minmax(0,1fr) max-content minmax(0,auto);
  grid-template-areas:"thumb time coin finance" "thumb title title title";
  align-items:start;gap:6px 12px;padding:10px;min-width:0;min-height:0;
  box-sizing:border-box;cursor:default
}
.archive-transaction .portalStreamItem .portalStreamRow:not(:has(.portalStreamThumb img)){
  grid-template-columns:minmax(0,1fr) max-content minmax(0,auto);
  grid-template-areas:"time coin finance" "title title title"
}
.archive-transaction .portalStreamItem .portalStreamRow>.portalStreamThumb{
  grid-area:thumb;display:flex;visibility:visible;width:104px;height:56px
}
.archive-transaction .portalStreamItem .portalStreamRow>.portalStreamThumb:not(:has(img)){display:none}
.archive-transaction .portalStreamItem .portalStreamRow>.portalStreamTime{
  grid-area:time;display:block;min-width:0;width:auto;white-space:normal;overflow-wrap:anywhere
}
.archive-transaction .portalStreamItem .portalStreamRow>.portalStreamCoin{
  grid-area:coin;display:block;justify-self:start;width:auto;min-width:0
}
.archive-transaction .portalStreamItem .portalStreamRow>.portalStreamFinance{
  grid-area:finance;min-width:0;white-space:normal;overflow-wrap:anywhere
}
.archive-transaction .portalStreamItem .portalStreamRow>.portalStreamFinance:empty{display:none}
.archive-transaction .portalStreamItem .portalStreamRow>:is(.portalStreamTitle,.portalStreamYaml){
  grid-area:title;display:block;min-width:0;width:100%;max-width:none;
  box-sizing:border-box;white-space:normal;overflow-wrap:anywhere;
  word-break:normal;overflow:visible;text-overflow:clip;
  -webkit-line-clamp:unset;line-height:1.45
}
.archive-transaction .portalStreamYaml .portalYamlPre{white-space:pre-wrap;overflow-wrap:anywhere;max-height:none;overflow:visible;margin:0}
.archive-transaction .portalStreamTitle :is(.portalStreamHeading,.portalStreamOpReturn,.portalStreamMetadata){
  display:block;max-width:none;min-width:0;width:auto;white-space:pre-wrap;
  overflow-wrap:anywhere;word-break:normal;overflow:visible;-webkit-line-clamp:unset
}
@media(max-width:600px){
  .archive-transaction .portalStreamItem .portalStreamRow{
    grid-template-columns:80px minmax(0,1fr) max-content;
    grid-template-areas:"thumb time coin" "title title title" "finance finance finance"
  }
  .archive-transaction .portalStreamItem .portalStreamRow:not(:has(.portalStreamThumb img)){
    grid-template-columns:minmax(0,1fr) max-content;
    grid-template-areas:"time coin" "title title" "finance finance"
  }
  .archive-transaction .portalStreamItem .portalStreamRow>.portalStreamThumb{width:80px;height:46px}
}
.archive-source{display:block;font-size:.75rem;overflow-wrap:anywhere;padding:.25rem}
.archive-transaction img{max-width:100%;object-fit:contain}
`);
    // Guard against the live grid's positional columns returning after
    // serialization. Test real archive CSS with and without thumbnails.
    const check = await context.newPage();
    try {
      for (const width of [375, 600, 930, 1280]) {
        await check.setViewportSize({width,height:800});
        await check.setContent('<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1"><style>'+
          fs.readFileSync(cssFile,"utf8")+'</style>'+
          [false,true].map(thumb=>'<article class="archive-transaction"><div class="portalStreamItem isCompactGeneric"><div class="portalStreamRow">'+
            '<span class="portalStreamThumb '+(thumb?'':'isEmpty')+'">'+(thumb?'<img alt="thumbnail">':'')+'</span>'+
            '<a class="portalStreamTime">2026-11-22 12:00 UTC</a><span class="portalStreamCoin">BSV</span>'+
            '<span class="portalStreamTitle"><span class="portalStreamOpReturn">'+
            'Example archived payload '.repeat(8)+'</span></span><span class="portalStreamFinance"></span></div></div></article>').join(""));
        const bad = await check.evaluate(()=>[...document.querySelectorAll(".portalStreamRow")].some(row=>{
          const w=row.getBoundingClientRect().width;
          const t=row.querySelector(".portalStreamTitle").getBoundingClientRect().width;
          return t < w*.65 || row.scrollWidth > row.clientWidth+2;
        }));
        if(bad) throw Error("Static row layout regression at "+width+"px");
      }
      console.log("Static row layout checked at 375, 600, 930 and 1280px");
    } finally {await check.close();}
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
              // Static pages have no [more] control: retain all YAML.
              node.querySelectorAll("pre[data-format]").forEach(p=>p.removeAttribute("data-preview"));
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
      html=html.replace("<style>",'<link rel="stylesheet" href="'+escape(rel(file,cssFile))+'?rev=archive-row-v3"><style>');
      fs.writeFileSync(file,html);
    }
    console.log("Native Chisel rows:",rendered,"fallbacks:",failed,JSON.stringify([...reasons].slice(0,15)));
    if(!rendered && failed) throw Error("No native Chisel rows rendered; refusing to deploy");
  } finally {await browser.close();}
}
main().catch(error=>{console.error(error);process.exitCode=1;});
