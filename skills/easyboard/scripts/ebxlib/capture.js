// Native rendered area only. No desktop access or visibility changes.
const a=__CLI__.args, c=eda.dmt_EditorControl;
const current=async()=> (await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid;
const tab=await c.openDocument(a.pcbUuid);
if (!tab) throw Error('PCB 标签不可用');
await c.activateDocument(tab);
if (!await c.waitForDocumentReady(tab,60000) || await current()!==a.pcbUuid)
  throw Error('当前 PCB 不符或尚未就绪');
if (await c.zoomToAllPrimitives()===false) throw Error('PCB 全图缩放失败');
const blob=await c.getCurrentRenderedAreaImage(tab);
if (!blob?.size || await current()!==a.pcbUuid) throw Error('PCB 渲染为空或文档已切换');
if (!await eda.sys_FileSystem.saveFileToFileSystem(a.imagePath,blob)) throw Error('PCB 原生图片写入失败');
return {size:blob.size,pcbUuid:a.pcbUuid};
