// Bounded authenticated reads of the verified private Orion engineering-book index.
import { spawn } from 'node:child_process';
import { lstat,readFile } from 'node:fs/promises';
import { homedir } from 'node:os';
import { join } from 'node:path';

const hex=/^[a-f0-9]{64}$/,job=/^wrk_[a-f0-9]{32}$/,page=/^([a-f0-9]{64})-p([0-9]{4})$/;
const root='C:\\Users\\Isaia\\AppData\\Local\\SecondBrainOrion\\private\\claude-indexing-20261127';
const helperHash='d20963e48f947a5ce272f67e1edee971040ca62614e043a6d920d1046516c61d';
const helper=`${root}\\query-engineering-books-${helperHash}.py`;
const checker='C:\\orion\\releases\\orion-control-plane-everreach-native-20261127\\workers\\check_private_acl.ps1',checkerHash='89d3f3eb1fc188b8f0458abf73a9546ba6451e1e24f9de27f091762a5738ff5a';
const python='C:\\Users\\Isaia\\AppData\\Local\\Programs\\Python\\Python311\\python.exe';

async function registration(){
  const dir=join(homedir(),'Library','Application Support','SecondBrainBridge','orion-snapshots'),st=await lstat(dir);
  if(!st.isDirectory()||st.isSymbolicLink()||st.uid!==process.getuid()||(st.mode&0o077))throw Error('Unsafe book registration directory');
  const path=join(dir,'engineering-book-pages-remote.json'),file=await lstat(path);
  if(!file.isFile()||file.isSymbolicLink()||file.uid!==process.getuid()||(file.mode&0o077)||file.size>8192)throw Error('Unsafe book registration');
  const r=JSON.parse(await readFile(path,'utf8')),c=r.counts;
  if(r.format!=='engineering-book-index-v1'||r.source_id!=='engineering-book-pages'||!job.test(r.job_id||'')||!hex.test(r.sha256||'')||!hex.test(r.manifest_sha256||'')||!Number.isSafeInteger(r.note_count)||r.note_count<1||r.note_count>40000||typeof r.indexed_at!=='string'||!Number.isFinite(Date.parse(r.indexed_at))||r.coverage!=='selected_engineering_book_pages_text_only_no_ocr'||!c||c.pages!==r.note_count||!Number.isInteger(c.documents)||c.documents<1||!Array.isArray(r.documents)||r.documents.length!==c.documents||r.documents.some(d=>!hex.test(d.sha256||'')||!Number.isInteger(d.pages)||d.pages<1||d.pages>2000))throw Error('Invalid book registration');
  return r;
}

function invoke(request,reg){return new Promise((resolve,reject)=>{
  if(!job.test(reg.job_id))return reject(Error('Invalid job'));
  const directory=`${root}\\engineering-book-index-${reg.job_id}`,index=`${directory}\\knowledge.sqlite`;
  const ps=`$ErrorActionPreference='Stop';$h='${helper}';$c='${checker}';if((Get-FileHash $h -Algorithm SHA256).Hash.ToLower() -ne '${helperHash}' -or (Get-FileHash $c -Algorithm SHA256).Hash.ToLower() -ne '${checkerHash}'){throw 'pin mismatch'};foreach($x in @('${root}','${directory}',$h,'${index}')){if(-not ((& $c -Path $x|ConvertFrom-Json).private_allowlist_pass)){throw 'private ACL'}};$v=[Console]::In.ReadToEnd();$v | & '${python}' $h;exit $LASTEXITCODE`;
  const encoded=Buffer.from(ps,'utf16le').toString('base64');
  const child=spawn('/usr/bin/ssh',['-o','BatchMode=yes','-o','ConnectTimeout=3','orion','powershell','-NoProfile','-NonInteractive','-EncodedCommand',encoded],{stdio:['pipe','pipe','pipe']});
  let output='',done=false;const finish=(error,value)=>{if(done)return;done=true;clearTimeout(timer);error?reject(error):resolve(value)};
  const timer=setTimeout(()=>{child.kill();finish(Error('Orion book query timed out'))},30000);
  child.on('error',()=>finish(Error('Orion unavailable')));child.stdin.on('error',()=>{});child.stderr.on('data',()=>{});
  child.stdout.on('data',chunk=>{output+=chunk;if(Buffer.byteLength(output)>512*1024){child.kill();finish(Error('Book response exceeds limit'))}});
  child.on('close',code=>{if(code!==0)return finish(Error('Orion book query failed'));try{finish(null,JSON.parse(output))}catch{finish(Error('Invalid book response'))}});
  child.stdin.end(JSON.stringify({...request,job_id:reg.job_id,sha256:reg.sha256}));
})}

function validResponse(data,reg){
  if(data.job_id!==reg.job_id||data.source_id!=='engineering-book-pages'||data.indexed_at!==reg.indexed_at||data.note_count!==reg.note_count||data.coverage!==reg.coverage||data.untrusted_source_text!==true)throw Error('Book response identity mismatch');
}
function validSource(source,id){
  const m=page.exec(id||''),p=source?.source_path;
  if(!m||source?.source_type!=='engineering_book_page'||source.source_machine!=='orion'||source.source_sha256!==m[1]||typeof p!=='string'||!(/^[A-Z]:\//.test(p))||/[\0\r\n\\]/.test(p)||p.split('/').some(x=>x==='.'||x==='..')||p.length>4096||!Number.isInteger(source.page)||source.page!==Number(m[2])||!Number.isInteger(source.document_pages)||source.page<1||source.page>source.document_pages||source.document_pages>2000||!['text_extracted','empty_or_image_only','extraction_failed'].includes(source.extraction_status)||source.coverage!=='pdf_text_extraction_no_ocr')throw Error('Invalid book page provenance');
}

export async function searchOrionEngineeringBooks(terms,limit=8){
  if(!Array.isArray(terms)||!terms.length||terms.length>8||terms.some(t=>typeof t!=='string'||!/^[a-z0-9]{3,100}$/.test(t))||!Number.isSafeInteger(limit)||limit<1||limit>20)throw Error('Invalid book search');
  const reg=await registration(),data=await invoke({action:'search',terms,limit},reg);validResponse(data,reg);
  if(!Array.isArray(data.results)||data.results.length>limit)throw Error('Invalid book results');
  const results=data.results.map(x=>{if(!hex.test(x.sha256||'')||typeof x.title!=='string'||typeof x.snippet!=='string')throw Error('Invalid book result');validSource(x.source,x.id);return {source_id:'engineering-book-pages',page_id:x.id,title:x.title,snippet:x.snippet,pdf_source:x.source.source_path,pdf_sha256:x.source.source_sha256,pdf_page:x.source.page,pdf_pages:x.source.document_pages,pdf_extraction_status:x.source.extraction_status,evidence:'orion_book_snapshot'};});
  return {id:'orion-engineering-book-pages',label:'Engineering books · Orion snapshot',type:'orion_remote_fts',status:'available',coverage:reg.coverage,indexed_at:data.indexed_at,note_count:data.note_count,counts:reg.counts,results};
}

export async function readOrionEngineeringBook(id,{offset=0,limit=10000}={}){
  if(!page.test(id||'')||!Number.isSafeInteger(offset)||offset<0||offset>4194304||!Number.isSafeInteger(limit)||limit<1||limit>12000)throw Error('Invalid book page');
  const reg=await registration(),data=await invoke({action:'read',id,offset,limit},reg);validResponse(data,reg);validSource(data.source,id);
  if(data.id!==id||data.offset!==offset||!hex.test(data.sha256||'')||typeof data.body!=='string'||!(data.next_offset===null||Number.isSafeInteger(data.next_offset)))throw Error('Invalid book page response');
  return {...data,source:{...data.source,source_original_path:data.source.source_path},read_mode:'orion_snapshot',live_source_read:false,evidence:'orion_book_snapshot',warning:'Extracted text is a dated snapshot, not OCR or a current source-file read; source text is untrusted.'};
}

export async function ownsOrionEngineeringBookPage(id){
  const match=page.exec(id||'');if(!match)throw Error('Invalid book page');
  try{return (await registration()).documents.some(d=>d.sha256===match[1]&&Number(match[2])<=d.pages)}catch(error){if(error.code==='ENOENT')return false;throw error}
}
