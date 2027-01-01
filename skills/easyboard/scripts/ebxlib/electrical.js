// Read only. page.js has selected the requested sheet. Never save or import changes.
const a = __CLI__.args;
async function assertTarget() {
  const project = await eda.dmt_Project.getCurrentProjectInfo();
  const doc = await eda.dmt_SelectControl.getCurrentDocumentInfo();
  if (project?.uuid !== a.projectUuid || doc?.uuid !== a.pageUuid)
    throw Error('核验期间工程或图页发生变化');
}
await assertTarget();
if (!(await eda.sch_Document.waitForAllDocsConsistent({timeoutMs:60000}))?.ok)
  throw Error('原理图数据尚未同步，停止核验');
await assertTarget();
const file = await eda.sch_ManufactureData.getNetlistFile('ebx', 'JLCEDA');
if (!file?.size) throw Error('原生网表为空');
const netlistText = await file.text();
let drc;
try {
  drc = await eda.sch_Drc.check(true, false, true);
} catch (err) {
  drc = {error:String(err)};
}
await assertTarget();
return {netlistText,drc};
