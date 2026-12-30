import {billing} from '@/lib/billing';
import {download} from '@/lib/finance';
import {path,type Data,type Report,type Row} from '@/lib/analytics';
import {zipSync,strToU8} from 'fflate';
import {jsPDF} from 'jspdf';
export async function allRows(rid:string,report:Report,start:string,end:string,grain:string){
 if(report==='overview')throw Error('Select a detailed report');
 const rows:Row[]=[];
 for(let offset=0;offset<10000;offset+=50){
  const data=await billing<Data>(path(rid,report,start,end,offset,grain));
  if(!Array.isArray(data.items))throw Error('Invalid report response');
  rows.push(...data.items);
  if(!data.has_more)return rows;
 }
 throw Error('Report exceeds 10000 rows');
}
export function columns(rows:Row[]){return Array.from(new Set(rows.flatMap(Object.keys)));}
export async function workbook(rows:Row[],title:string){
 const esc=(s:string)=>s.replace(/[\x00-\x08\x0b\x0c\x0e-\x1f]/g,'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
 const keys=columns(rows);const values=[[title],keys,...rows.map(r=>keys.map(k=>String(r[k]??'')))];
 const xml=values.map((r,i)=>`<row r="${i+1}">${r.map(s=>`<c t="inlineStr"><is><t xml:space="preserve">${esc(s)}</t></is></c>`).join('')}</row>`).join('');
 const files={
 '[Content_Types].xml':'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>',
 '_rels/.rels':'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>',
 'xl/workbook.xml':'<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Report" sheetId="1" r:id="rId1"/></sheets></workbook>',
 'xl/_rels/workbook.xml.rels':'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>',
 'xl/worksheets/sheet1.xml':`<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>${xml}</sheetData></worksheet>`};
 return Uint8Array.from(zipSync(Object.fromEntries(Object.entries(files).map(([k,v])=>[k,strToU8(v)])))).buffer;
}
export function pdf(rows:Row[],title:string){
 const doc=new jsPDF();let y=15;doc.setFontSize(10);
 const line=(s:string)=>{for(const part of doc.splitTextToSize(s.replace(/[^\x20-\x7e]/g,'?'),180) as string[]){if(y>280){doc.addPage();y=15;}doc.text(part,15,y);y+=5;}};
 line(title);if(!rows.length)line('No records');
 rows.forEach((row,i)=>{line(`Record ${i+1}`);for(const [k,v] of Object.entries(row))line(`${k}: ${v??''}`);y+=3;});return doc;
}
export async function exportReport(rows:Row[],title:string,format:'xlsx'|'pdf',name:string){
 if(format==='xlsx'){const bytes=await workbook(rows,title);download(new Blob([new Uint8Array(bytes as ArrayBuffer)],{type:'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'}),name+'.xlsx');}
 else download(pdf(rows,title).output('blob'),name+'.pdf');
}
