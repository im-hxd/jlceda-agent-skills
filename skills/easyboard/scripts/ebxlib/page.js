// Confirm the active sheet on both sides of the upstream native PNG export.
const {pageUuid,activate}=__CLI__.args, c=eda.dmt_EditorControl;
if (activate) {
  const tab=await c.openDocument(pageUuid);
  if (!tab) throw Error('无法打开目标图页');
  await c.activateDocument(tab);
  if (!await c.waitForDocumentReady(tab,60000)) throw Error('目标图页未就绪');
}
const sch=(await eda.dmt_Schematic.getAllSchematicsInfo()).find(s=>s.page?.some(p=>p.uuid===pageUuid));
if (!sch?.uuid || (await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid!==pageUuid)
  throw Error('当前文档与导出目标不符');
return {uuid:sch.uuid,count:sch.page.length};
