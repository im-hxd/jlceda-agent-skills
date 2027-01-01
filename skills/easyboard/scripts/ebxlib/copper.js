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
  const vias = (await eda.pcb_PrimitiveVia.getAll()).map(v => ({
    net: v.getState_Net() || '', x: v.getState_X(), y: v.getState_Y(),
    d: v.getState_Diameter(), hole: v.getState_HoleDiameter(), type: v.getState_ViaType()
  }));
  const silk = {};
  for (const c of await eda.pcb_PrimitiveComponent.getAll()) {
    const ref = c.getState_Designator();
    if (!ref) continue;
    if (Object.hasOwn(silk, ref)) throw Error('duplicate ref ' + ref);
    const attrs = await eda.pcb_PrimitiveAttribute.getAll(c.getState_PrimitiveId());
    const d = attrs.find(t => String(t.getState_Key()).toLowerCase() === 'designator');
    silk[ref] = d ? {side:c.getState_Layer(), layer:d.getState_Layer(), x:d.getState_X(), y:d.getState_Y(),
      fontSize:d.getState_FontSize(), lineWidth:d.getState_LineWidth(), rotation:d.getState_Rotation(),
      visible:d.getState_ValueVisible(), align:d.getState_AlignMode(), keyVisible:d.getState_KeyVisible()} : null;
  }
  const project = await eda.dmt_Project.getCurrentProjectInfo();
  if (!project?.uuid) throw Error('missing project UUID');
  const board = (await eda.dmt_Board.getAllBoardsInfo()).find(b => b.pcb?.uuid === a.pcbUuid);
  return {projectUuid: project.uuid, schematicUuid: board?.schematic?.uuid || null,
    pours, regions, otherCopper, vias, silk};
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
const rebuilt = await eda.pcb_PrimitivePour.rebuildAllCopperRegions();
if (!Array.isArray(rebuilt) || (a.pours.length && !rebuilt.length)) throw Error('copper rebuild failed');
if (!await eda.pcb_Document.save()) throw Error('save failed');
return created;
