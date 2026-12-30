// Called only after matching the reviewed snapshot. No deletion or reroute.
const a = __CLI__.args;
const active = await eda.dmt_SelectControl.getCurrentDocumentInfo();
if (active?.uuid !== a.pcbUuid) throw Error('PCB UUID changed');
const created = {lines: [], vias: [], pours: []};
if (a.read) {
  const pours = (await eda.pcb_PrimitivePour.getAll()).map(p => ({
    id: p.getState_PrimitiveId(), net: p.getState_Net(), layer: p.getState_Layer()
  }));
  const regions = (await eda.pcb_PrimitiveRegion.getAll()).map(r => r.getState_PrimitiveId());
  const otherCopper = (await eda.pcb_PrimitiveFill.getAll())
    .filter(f => a.layers.includes(f.getState_Layer())).map(f => f.getState_PrimitiveId());
  return {pours, regions, otherCopper};
}
for (const p of a.pours) {
  const [x,y,X,Y] = p.rect;
  const poly = eda.pcb_MathPolygon.createPolygon([x,y,'L', X,y, X,Y, x,Y, x,y]);
  const obj = await eda.pcb_PrimitivePour.create(p.net,p.layer,poly,'solid',false,
    'EBX_'+p.net+'_'+p.layer,1);
  created.pours.push(obj.getState_PrimitiveId());
}
for (const line of a.lines) {
  const obj = await eda.pcb_PrimitiveLine.create(...line,false);
  created.lines.push(obj.getState_PrimitiveId());
}
for (const via of a.vias) {
  const obj = await eda.pcb_PrimitiveVia.create(...via);
  created.vias.push(obj.getState_PrimitiveId());
}
await eda.pcb_PrimitivePour.rebuildAllCopperRegions();
if (!await eda.pcb_Document.save()) throw Error('save failed');
return created;
