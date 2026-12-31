// Offline model of the editor APIs. No connection to any editor or project.
const fs = require("fs");
const assert = require("assert").strict;
const AsyncFunction = Object.getPrototypeOf(async () => {}).constructor;
const render = new AsyncFunction("eda", "__CLI__", fs.readFileSync(process.argv[2], "utf8"));
const args = JSON.parse(fs.readFileSync(0, "utf8"));
const item = args.pages[0].items[0];
const events = [];
let current;
const ok = async () => ({ok:true});
const primitive = name => ({
  getAllPrimitiveId:async () => [],
  create:async (...params) => {
    events.push([current,name,...params]);
    return {getState_PrimitiveId:() => name+events.length, getState_Content:() => params[2]};
  },
});
const api = {
  sch_PrimitiveRectangle:primitive("rect"), sch_PrimitiveText:primitive("text"),
  dmt_Project:{getCurrentProjectInfo:async () => ({uuid:args.projectId})},
  dmt_SelectControl:{getCurrentDocumentInfo:async () => ({uuid:current})},
  dmt_EditorControl:{
    openDocument:async id => id, activateDocument:async id => {current=id},
    waitForDocumentReady:async () => true, closeDocument:async () => true
  },
  sch_Document:{save:async () => !!events.push([current,"save"]), waitForAllDocsConsistent:ok},
  sch_SourceDocument:{waitForPersistReady:ok}
};
(async () => {
  const result=await render(api,{args});
  assert.equal(result.zones.length,2);
  for(const page of ["one","two"]){
    const log=events.filter(e => e[0]===page);
    if(page==="two"){
      assert.equal(log.filter(e=>e[1]==="rect").length,1);
      assert.deepEqual(log[0].slice(-5),["#000000","none",1,0,"None"]);
      assert.equal(log[1][4],"01  输入保护与双路供电    12 V / USB VBUS");
      assert.equal(log.at(-1)[1],"save");
      continue;
    }
    assert.deepEqual(log[1].slice(2),[item.x,item.y+item.height,item.width,24,0,0,"#CFDFE7","#EAF2F6",1,0,"Solid"]);
    assert.equal(log[3][4],"01");
    assert.equal(log[3].at(-1),5);
    assert.equal(log[5].at(-1),8);
    assert.equal(log.at(-1)[1],"save");
  }
  events.length=0;
  api.sch_PrimitiveText.getAllPrimitiveId=async () => ["user-note"];
  await assert.rejects(render(api,{args}),/停止重复/);
  assert.equal(events.length,0);
})().catch(e => {console.error(e);process.exitCode=1});
