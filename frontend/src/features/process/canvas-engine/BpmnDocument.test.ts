import { describe, expect, it } from "vitest";
import { BpmnDocument } from "./BpmnDocument";
import { businessObject, NS, type CanvasElement } from "./types";
const xml = '<?xml version="1.0" encoding="UTF-8"?>\n<!-- retained source -->\n<bpmn:definitions xmlns:bpmn="' + NS.bpmn + '" xmlns:bpmndi="' + NS.bpmndi + '" xmlns:dc="' + NS.dc + '" xmlns:di="' + NS.di + '" xmlns:delir="' + NS.delir + '" xmlns:vendor="urn:vendor" targetNamespace="urn:contract"><bpmn:process id="process" isExecutable="false"><bpmn:startEvent id="start"/><bpmn:userTask id="task" name="Verify" delir:owner="Operations" vendor:flag="keep"><bpmn:extensionElements><vendor:payload mode="strict"><vendor:item>opaque data</vendor:item></vendor:payload></bpmn:extensionElements><bpmn:documentation><![CDATA[notes & traceability]]></bpmn:documentation><bpmn:incoming>flow</bpmn:incoming></bpmn:userTask><bpmn:sequenceFlow id="flow" sourceRef="start" targetRef="task"><bpmn:conditionExpression><![CDATA[amount > 10 && approved]]></bpmn:conditionExpression></bpmn:sequenceFlow></bpmn:process><bpmndi:BPMNDiagram id="diagram"><bpmndi:BPMNPlane id="plane" bpmnElement="process"><bpmndi:BPMNShape id="start_di" bpmnElement="start"><dc:Bounds x="20" y="40" width="36" height="36"/></bpmndi:BPMNShape><bpmndi:BPMNShape id="task_di" bpmnElement="task" vendor:style="keep"><dc:Bounds x="150" y="20" width="160" height="88"/></bpmndi:BPMNShape><bpmndi:BPMNEdge id="flow_di" bpmnElement="flow"><di:waypoint x="56" y="58"/><di:waypoint x="150" y="58"/></bpmndi:BPMNEdge></bpmndi:BPMNPlane></bpmndi:BPMNDiagram></bpmn:definitions>';
function importDocument(source = xml) {
    const doc = new BpmnDocument(source);
    const elements = doc.records.map(record => ({ ...record })) as unknown as CanvasElement[];
    for (const element of elements) {
        const record = doc.records.find(r => r.id === element.id)!;
        if (record.sourceId)
            element.source = elements.find(el => el.id === record.sourceId);
        if (record.targetId)
            element.target = elements.find(el => el.id === record.targetId);
    }
    doc.setBaseline(elements);
    return { doc, elements };
}
const parse = (source: string) => new DOMParser().parseFromString(source, "application/xml");
describe("DeliR BPMN document contract", () => {
    it("gives a foreign semantic-only BPMN a stable visible layout across imports", () => {
        const source = `<?xml version="1.0"?><bpmn:definitions xmlns:bpmn="${NS.bpmn}" targetNamespace="urn:foreign"><bpmn:process id="P"><bpmn:startEvent id="Start"/><bpmn:task id="Work" name="Review"/><bpmn:endEvent id="End"/><bpmn:sequenceFlow id="F1" sourceRef="Start" targetRef="Work"/><bpmn:sequenceFlow id="F2" sourceRef="Work" targetRef="End"/></bpmn:process></bpmn:definitions>`;
        const first = new BpmnDocument(source), second = new BpmnDocument(source);
        expect(first.records.map(({id,x,y,width,height}) => ({id,x,y,width,height}))).toEqual(second.records.map(({id,x,y,width,height}) => ({id,x,y,width,height})));
        expect(first.records.map(record => record.id)).toEqual(["Start", "Work", "End", "F1", "F2"]);
        const elements = first.records.map(record => ({...record})) as unknown as CanvasElement[];
        first.setBaseline(elements);
        expect(first.serialize(elements)).toBe(source);
    });
    it("returns the exact source, including prolog and comments, for navigation and an undone edit", () => {
        const { doc, elements } = importDocument();
        expect(doc.serialize(elements)).toBe(xml);
        const task = elements.find(el => el.id === "task")!;
        task.businessObject.name = "Renamed";
        expect(doc.serialize(elements)).not.toBe(xml);
        task.businessObject.name = "Verify";
        expect(doc.serialize(elements)).toBe(xml);
    });
    it("preserves an imported association without DI across a move and repeated exports", () => {
        const source = xml.replace("</bpmn:process>", '<bpmn:textAnnotation id="note"><bpmn:text>Imported note</bpmn:text></bpmn:textAnnotation><bpmn:association id="annotation_link" sourceRef="task" targetRef="note"/></bpmn:process>');
        const { doc, elements } = importDocument(source);
        expect(doc.serialize(elements)).toBe(source);
        elements.find(el => el.id === "task")!.x += 30;
        const saved = doc.serialize(elements);
        expect(parse(saved).getElementById("annotation_link")?.getAttribute("targetRef")).toBe("note");
        const again = importDocument(saved);
        expect(again.doc.serialize(again.elements)).toBe(saved);
    });
    it("edits name, geometry and enterprise metadata without losing vendor extensions, conditions, IDs or DI attributes", () => {
        const { doc, elements } = importDocument();
        const task = elements.find(el => el.id === "task")!;
        task.businessObject.name = "Checked";
        task.x += 25;
        task.businessObject.$attrs["delir:owner"] = "Finance";
        const saved = parse(doc.serialize(elements));
        expect(saved.querySelector("parsererror")).toBeNull();
        const node = saved.getElementById("task")!;
        expect(node.getAttribute("name")).toBe("Checked");
        expect(node.getAttributeNS(NS.delir, "owner")).toBe("Finance");
        expect(node.getAttributeNS("urn:vendor", "flag")).toBe("keep");
        expect(saved.getElementsByTagNameNS("urn:vendor", "item")[0].textContent).toBe("opaque data");
        expect(saved.getElementsByTagNameNS(NS.bpmn, "conditionExpression")[0].textContent).toBe("amount > 10 && approved");
        expect(saved.getElementById("task_di")!.getAttributeNS("urn:vendor", "style")).toBe("keep");
        expect(saved.getElementById("task_di")!.getElementsByTagNameNS(NS.dc, "Bounds")[0].getAttribute("x")).toBe("175");
        const flow = saved.getElementById("flow")!;
        expect(flow.getAttribute("sourceRef")).toBe("start");
        expect(flow.getAttribute("targetRef")).toBe("task");
        expect(Array.from(saved.getElementById("flow_di")!.getElementsByTagNameNS(NS.di, "waypoint")).map(p => p.getAttribute("x"))).toEqual(["56", "150"]);
    });
    it("removes deleted graph references and restores the original XML when the command is undone", () => {
        const { doc, elements } = importDocument();
        const kept = elements.filter(el => !["task", "flow"].includes(el.id));
        const saved = parse(doc.serialize(kept));
        expect(saved.getElementById("task")).toBeNull();
        expect(saved.getElementById("flow")).toBeNull();
        expect(saved.getElementById("task_di")).toBeNull();
        expect(saved.getElementById("start")).not.toBeNull();
        expect(doc.serialize(elements)).toBe(xml);
    });
    it("changes only the active DI plane while preserving alternate layouts", () => {
        const alternate = '<bpmndi:BPMNDiagram id="alternate"><bpmndi:BPMNPlane id="alternate_plane" bpmnElement="process"><bpmndi:BPMNShape id="alternate_task_di" bpmnElement="task"><dc:Bounds x="900" y="800" width="160" height="88"/></bpmndi:BPMNShape></bpmndi:BPMNPlane></bpmndi:BPMNDiagram>';
        const { doc, elements } = importDocument(xml.replace("</bpmn:definitions>", alternate + "</bpmn:definitions>"));
        expect(doc.records).toHaveLength(3);
        elements.find(el => el.id === "task")!.x = 175;
        const saved = parse(doc.serialize(elements));
        expect(saved.getElementById("alternate_task_di")!.getElementsByTagNameNS(NS.dc, "Bounds")[0].getAttribute("x")).toBe("900");
        expect(saved.getElementById("task_di")!.getElementsByTagNameNS(NS.dc, "Bounds")[0].getAttribute("x")).toBe("175");
    });
    it("uses a populated foreign diagram when an empty DI plane comes first", () => {
        const empty = '<bpmndi:BPMNDiagram id="empty"><bpmndi:BPMNPlane id="empty_plane" bpmnElement="process"/></bpmndi:BPMNDiagram>';
        const source = xml.replace('<bpmndi:BPMNDiagram id="diagram">', empty + '<bpmndi:BPMNDiagram id="diagram">');
        const {doc,elements} = importDocument(source);
        expect(doc.records.find(record => record.id === "task")?.x).toBe(150);
        elements.find(element => element.id === "task")!.x = 190;
        const saved = parse(doc.serialize(elements));
        expect(saved.getElementById("empty_plane")!.getElementsByTagNameNS(NS.bpmndi, "BPMNShape")).toHaveLength(0);
        expect(saved.getElementById("task_di")!.getElementsByTagNameNS(NS.dc, "Bounds")[0].getAttribute("x")).toBe("190");
    });
    it("updates incoming and outgoing references when a connection is reattached", () => {
        const { doc, elements } = importDocument();
        const next = { ...elements.find(el => el.id === "task")!, id: "next", businessObject: businessObject("bpmn:UserTask", { id: "next", name: "Next" }) };
        const flow = elements.find(el => el.id === "flow")!;
        flow.target = next;
        const saved = parse(doc.serialize([...elements, next]));
        expect(saved.getElementById("task")!.getElementsByTagNameNS(NS.bpmn, "incoming")).toHaveLength(0);
        expect(saved.getElementById("next")!.getElementsByTagNameNS(NS.bpmn, "incoming")[0].textContent).toBe("flow");
        expect(saved.getElementById("flow")!.getAttribute("targetRef")).toBe("next");
    });
    it("creates the semantic definitions required by data references and groups", () => {
        const { doc, elements } = importDocument(), base = elements.find(el => el.id === "task")!;
        const extra = ["DataObjectReference", "DataStoreReference", "Group"].map((type, index) => ({ ...base, id: "new_" + index, type: "bpmn:" + type, businessObject: businessObject("bpmn:" + type, { id: "new_" + index, name: "Information" }) }));
        const saved = parse(doc.serialize([...elements, ...extra]));
        expect(saved.getElementById(saved.getElementById("new_0")!.getAttribute("dataObjectRef")!)).not.toBeNull();
        expect(saved.getElementById(saved.getElementById("new_1")!.getAttribute("dataStoreRef")!)).not.toBeNull();
        expect(saved.getElementById(saved.getElementById("new_2")!.getAttribute("categoryValueRef")!)!.getAttribute("value")).toBe("Information");
    });

    it("creates independent participant processes and collaboration-owned message flows with unique IDs", () => {
        const {doc,elements}=importDocument();
        const root={id:"process",type:"bpmn:Process"} as CanvasElement;
        const pool=(id:string,x:number):CanvasElement=>({id,type:"bpmn:Participant",businessObject:businessObject("bpmn:Participant",{id,name:id}),parent:root,x,y:250,width:500,height:200});
        const first=pool("Company",20),second=pool("Partner",650);
        const flow:CanvasElement={id:"Message",type:"bpmn:MessageFlow",businessObject:businessObject("bpmn:MessageFlow",{id:"Message"}),source:first,target:second,x:0,y:0,width:0,height:0,waypoints:[{x:520,y:350},{x:650,y:350}]};
        const saved=parse(doc.serialize([...elements,first,second,flow]));
        const ids=Array.from(saved.querySelectorAll("[id]")).map(node=>node.id);
        expect(new Set(ids).size).toBe(ids.length);
        const collaboration=saved.getElementsByTagNameNS(NS.bpmn,"collaboration")[0];
        expect(collaboration.id).not.toBe("process");
        expect(saved.getElementById("Message")!.parentElement).toBe(collaboration);
        expect(saved.getElementById("Company")!.getAttribute("processRef")).toBeNull();
        expect(saved.getElementById("Partner")!.getAttribute("processRef")).toBeNull();
        expect(saved.getElementById("plane")!.getAttribute("bpmnElement")).toBe(collaboration.id);
        expect(new BpmnDocument(new XMLSerializer().serializeToString(saved)).records.filter(record=>record.type === "bpmn:MessageFlow")).toHaveLength(1);
    });
    it("imports a note attached to a sequence flow, as modelling tools export branch shares", () => {
        const source = xml.replace("</bpmn:process>", '<bpmn:textAnnotation id="share"><bpmn:text>94 %</bpmn:text></bpmn:textAnnotation><bpmn:association id="share_link" sourceRef="flow" targetRef="share"/></bpmn:process>')
            .replace("</bpmndi:BPMNPlane>", '<bpmndi:BPMNShape id="share_di" bpmnElement="share"><dc:Bounds x="90" y="100" width="60" height="30"/></bpmndi:BPMNShape><bpmndi:BPMNEdge id="share_link_di" bpmnElement="share_link"><di:waypoint x="100" y="58"/><di:waypoint x="100" y="100"/></bpmndi:BPMNEdge></bpmndi:BPMNPlane>');
        const { doc, elements } = importDocument(source);
        const link = doc.records.find(record => record.id === "share_link")!;
        expect(link.sourceId).toBe("flow");
        expect(link.targetId).toBe("share");
        expect(doc.serialize(elements)).toBe(source);
    });
    it("still rejects an association whose end is drawn nowhere", () => {
        const source = xml.replace("</bpmn:process>", '<bpmn:textAnnotation id="share"><bpmn:text>94 %</bpmn:text></bpmn:textAnnotation><bpmn:association id="share_link" sourceRef="missing" targetRef="share"/></bpmn:process>')
            .replace("</bpmndi:BPMNPlane>", '<bpmndi:BPMNShape id="share_di" bpmnElement="share"><dc:Bounds x="90" y="100" width="60" height="30"/></bpmndi:BPMNShape><bpmndi:BPMNEdge id="share_link_di" bpmnElement="share_link"><di:waypoint x="100" y="58"/><di:waypoint x="100" y="100"/></bpmndi:BPMNEdge></bpmndi:BPMNPlane>');
        expect(() => new BpmnDocument(source)).toThrow(/non ha estremi rappresentabili/);
    });
    it("rejects malformed or unrelated XML instead of replacing it with an empty diagram", () => {
        expect(() => new BpmnDocument("<broken")).toThrow();
        expect(() => new BpmnDocument("<definitions/>")).toThrow();
    });
    it("transfers existing nodes and internal flows into a pool process without losing payloads",()=>{
        const {doc,elements}=importDocument();
        const root={id:"process",type:"bpmn:Process"} as CanvasElement;
        const pool:CanvasElement={id:"Pool",type:"bpmn:Participant",parent:root,businessObject:businessObject("bpmn:Participant",{id:"Pool"}),x:0,y:0,width:600,height:400};
        for(const el of elements)el.parent=pool;
        const saved=parse(doc.serialize([...elements,pool]));
        const processId=saved.getElementById("Pool")!.getAttribute("processRef")!;
        for(const id of ["start","task","flow"])expect(saved.getElementById(id)!.parentElement!.id).toBe(processId);
        expect(saved.getElementsByTagNameNS("urn:vendor","item")[0].textContent).toBe("opaque data");
        expect(saved.getElementsByTagNameNS(NS.bpmn,"conditionExpression")[0].textContent).toBe("amount > 10 && approved");
        const reloaded=new BpmnDocument(new XMLSerializer().serializeToString(saved));
        expect(reloaded.records.filter(r=>r.id!=="Pool").every(r=>r.parentId==="Pool")).toBe(true);
        for(const el of elements)delete el.parent;
        expect(doc.serialize(elements)).toBe(xml);
    });
    it("makes a dropped task and its flow part of the destination lane and pool after reload",()=>{
        const {doc,elements}=importDocument();
        const root={id:"process",type:"bpmn:Process"} as CanvasElement;
        const pool:CanvasElement={id:"Pool",type:"bpmn:Participant",parent:root,businessObject:businessObject("bpmn:Participant",{id:"Pool"}),x:0,y:0,width:600,height:400};
        const lane:CanvasElement={id:"Lane",type:"bpmn:Lane",parent:pool,businessObject:businessObject("bpmn:Lane",{id:"Lane"}),x:30,y:0,width:570,height:400};
        const note:CanvasElement={id:"Note",type:"bpmn:TextAnnotation",parent:lane,businessObject:businessObject("bpmn:TextAnnotation",{id:"Note",name:"Check"}),x:300,y:150,width:100,height:60};
        for(const element of elements)element.parent=element.waypoints ? root : lane;
        const saved=doc.serialize([...elements,pool,lane,note]);
        const parsed=parse(saved), processId=parsed.getElementById("Pool")!.getAttribute("processRef")!;
        expect(parsed.getElementById("task")!.parentElement!.id).toBe(processId);
        expect(parsed.getElementById("flow")!.parentElement!.id).toBe(processId);
        expect(Array.from(parsed.getElementById("Lane")!.getElementsByTagNameNS(NS.bpmn,"flowNodeRef")).map(ref=>ref.textContent).sort()).toEqual(["start","task"]);
        expect(parsed.getElementById("Note")!.getAttributeNS(NS.delir,"canvasLaneRef")).toBe("Lane");
        const reloaded=new BpmnDocument(saved);
        expect(reloaded.records.find(record=>record.id==="task")?.parentId).toBe("Lane");
        expect(reloaded.records.find(record=>record.id==="Note")?.parentId).toBe("Lane");
        expect(reloaded.records.find(record=>record.id==="flow")?.parentId).toBe("Pool");
        const again=reloaded.records.map(record=>({...record})) as unknown as CanvasElement[];
        const byId=new Map(again.map(element=>[element.id,element]));
        for(const element of again){element.parent=byId.get(reloaded.records.find(record=>record.id===element.id)?.parentId ?? "") ?? root;const record=reloaded.records.find(record=>record.id===element.id)!;element.source=byId.get(record.sourceId ?? "");element.target=byId.get(record.targetId ?? "");}
        reloaded.setBaseline(again);
        expect(reloaded.serialize(again)).toBe(saved);
    });
});
