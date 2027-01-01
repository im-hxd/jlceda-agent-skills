// Read only. Never infer blank from a failed query or a missing document.
const a = __CLI__.args;
let p;
for (let i=0; i<20 && !p; i++) {
  p = await eda.dmt_Project.getCurrentProjectInfo();
  if (!p) await new Promise(resolve => eda.sys_Timer.setTimeoutTimer('ebx-'+Math.random(),1000,resolve));
}
if (!p?.uuid || !await eda.dmt_Project.waitForReady(p.uuid,60000)) throw Error('目标工程未就绪');
const boards = await eda.dmt_Board.getAllBoardsInfo();
if (!Array.isArray(boards) || boards.some(b=>!b?.name)) throw Error('无法核对板列表');
if (a.readOnly) {
  const sheets=await eda.dmt_Schematic.getAllSchematicsInfo();
  return {projectUuid:p.uuid, sheets:sheets.map(s=>({
    schematicUuid:s.uuid, pageUuid:s.page?.[0]?.uuid,
    boardName:boards.find(b=>b.schematic?.uuid===s.uuid)?.name
  }))};
}
if (!a.blank) return {projectUuid:p.uuid,
  documentNames:[...(await eda.dmt_Schematic.getAllSchematicsInfo()),...(await eda.dmt_Pcb.getAllPcbsInfo())].map(d=>d.name),
  boards:boards.map(b=>({
  boardName:b.name, schematicUuid:b.schematic?.uuid, pcbUuid:b.pcb?.uuid
}))};
const sch = (await eda.dmt_Schematic.getAllSchematicsInfo()).find(s=>s.uuid===a.schematicUuid);
if (p.uuid!==a.projectUuid || sch?.page?.length!==1 || sch.page[0].uuid!==a.pageUuid)
  throw Error('需要唯一空白图页，已有内容请先确认修改范围');
const c = eda.dmt_EditorControl;
const tab = await c.openDocument(a.pageUuid);
if (!tab) throw Error('无法打开图页');
await c.activateDocument(tab);
if (!await c.waitForDocumentReady(tab,60000) ||
    !(await eda.sch_Document.waitForAllDocsConsistent({timeoutMs:60000}))?.ok ||
    (await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid!==a.pageUuid)
  throw Error('无法确认当前图页');
for (const api of [eda.sch_PrimitiveWire,eda.sch_PrimitiveRectangle,eda.sch_PrimitiveText]) {
  const ids=await api.getAllPrimitiveId();
  if (!Array.isArray(ids) || ids.length) return false;
}
const parts=await eda.sch_PrimitiveComponent.getAll();
return Array.isArray(parts) && parts.every(x=>x.getState_ComponentType()==='sheet');
