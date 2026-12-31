// Styled, non-electrical objects only. Never fall back to drawing a second Source frame.
const a = __CLI__.args;
const control = eda.dmt_EditorControl;
const rectangles = eda.sch_PrimitiveRectangle;
const labels = eda.sch_PrimitiveText;
const wait = () => eda.sch_SourceDocument.waitForPersistReady({projectId:a.projectId,timeoutMs:60000});
if ((await eda.dmt_Project.getCurrentProjectInfo())?.uuid !== a.projectId) throw Error('工程不符');
if (!(await wait())?.ok) throw Error('器件写入尚未落盘');
const zones = [];
for (const {uuid,items} of a.pages) {
  const tab = await control.openDocument(uuid);
  if (!tab) throw Error('无法打开图页 ' + uuid);
  await control.activateDocument(tab);
  if (!await control.waitForDocumentReady(tab,60000) ||
      !(await eda.sch_Document.waitForAllDocsConsistent({timeoutMs:60000}))?.ok ||
      (await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid !== uuid)
    throw Error('图页未就绪或当前图页不符 ' + uuid);
  // New pages or explicitly cleared pages only. Never delete or overprint existing annotations.
  if ((await rectangles.getAllPrimitiveId()).length || (await labels.getAllPrimitiveId()).length)
    throw Error('图页存在矩形或文字，停止重复排版 ' + uuid);
  for (const z of items) {
    const ids = [];
    for (const [x,y,w,h,stroke,fill] of z.rectangles) {
      const r = await rectangles.create(x,y,w,h,0,0,stroke,fill,1,0,fill==='none'?'None':'Solid');
      if (!r?.getState_PrimitiveId()) throw Error('矩形未创建 ' + z.title);
      ids.push(r.getState_PrimitiveId());
    }
    // Create all text after the filled band so it stays in front.
    for (const [x,y,text,size,color,bold,align] of z.texts) {
      const t = await labels.create(x,y,text,0,color,null,size,bold,false,false,align);
      if (!t?.getState_PrimitiveId() || t.getState_Content()!==text)
        throw Error('分区文字未创建 ' + z.title);
      ids.push(t.getState_PrimitiveId());
    }
    zones.push({title:z.title,uuid,ids,ok:true});
  }
  if (!await eda.sch_Document.save() || !(await wait())?.ok) throw Error('分区未保存 ' + uuid);
  if (!await control.closeDocument(tab)) throw Error('图页未关闭 ' + uuid);
}
return {zones,persisted:await wait()};
