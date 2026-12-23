/** Un processo diviso in due fasi, scritto come lo scrive il compilatore. */
export const phasedProcess = `<?xml version="1.0" encoding="UTF-8"?>
<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" xmlns:bpmndi="http://www.omg.org/spec/BPMN/20100524/DI" xmlns:dc="http://www.omg.org/spec/DD/20100524/DC" xmlns:di="http://www.omg.org/spec/DD/20100524/DI" xmlns:phase="https://delir.app/schema/bpmn/phases" id="definitions">
  <bpmn:process id="process">
    <bpmn:startEvent id="start" name="Serve un bene"><bpmn:outgoing>f1</bpmn:outgoing></bpmn:startEvent>
    <bpmn:subProcess id="phase_1" name="Fase 1: Richiesta">
      <bpmn:documentation>DeliR phase context:
{"label": "Fase 1: Richiesta"}</bpmn:documentation>
      <bpmn:incoming>f1</bpmn:incoming><bpmn:outgoing>f2</bpmn:outgoing>
      <bpmn:laneSet id="roles_1"><bpmn:lane id="role_1" name="Richiedente"><bpmn:flowNodeRef>start_1</bpmn:flowNodeRef><bpmn:flowNodeRef>ask</bpmn:flowNodeRef><bpmn:flowNodeRef>end_1</bpmn:flowNodeRef></bpmn:lane></bpmn:laneSet>
      <bpmn:startEvent id="start_1"><bpmn:outgoing>i1</bpmn:outgoing></bpmn:startEvent>
      <bpmn:userTask id="ask" name="Compilare la richiesta"><bpmn:documentation>DeliR traceability: {"source_refs": ["steps:ask"]}</bpmn:documentation><bpmn:incoming>i1</bpmn:incoming><bpmn:outgoing>i2</bpmn:outgoing></bpmn:userTask>
      <bpmn:endEvent id="end_1" phase:continues="f2"><bpmn:incoming>i2</bpmn:incoming></bpmn:endEvent>
      <bpmn:sequenceFlow id="i1" sourceRef="start_1" targetRef="ask" phase:continues="f1"/>
      <bpmn:sequenceFlow id="i2" sourceRef="ask" targetRef="end_1"/>
    </bpmn:subProcess>
    <bpmn:subProcess id="phase_2" name="Fase 2: Approvazione">
      <bpmn:incoming>f2</bpmn:incoming><bpmn:outgoing>f3</bpmn:outgoing>
      <bpmn:laneSet id="roles_2"><bpmn:lane id="role_2" name="Responsabile"><bpmn:flowNodeRef>start_2</bpmn:flowNodeRef><bpmn:flowNodeRef>approve</bpmn:flowNodeRef><bpmn:flowNodeRef>end_2</bpmn:flowNodeRef></bpmn:lane></bpmn:laneSet>
      <bpmn:startEvent id="start_2"><bpmn:outgoing>i3</bpmn:outgoing></bpmn:startEvent>
      <bpmn:userTask id="approve" name="Approvare la richiesta"><bpmn:incoming>i3</bpmn:incoming><bpmn:outgoing>i4</bpmn:outgoing></bpmn:userTask>
      <bpmn:endEvent id="end_2" phase:continues="f3"><bpmn:incoming>i4</bpmn:incoming></bpmn:endEvent>
      <bpmn:sequenceFlow id="i3" sourceRef="start_2" targetRef="approve" phase:continues="f2"/>
      <bpmn:sequenceFlow id="i4" sourceRef="approve" targetRef="end_2"/>
    </bpmn:subProcess>
    <bpmn:endEvent id="end" name="Bene ordinato"><bpmn:incoming>f3</bpmn:incoming></bpmn:endEvent>
    <bpmn:sequenceFlow id="f1" sourceRef="start" targetRef="phase_1"/>
    <bpmn:sequenceFlow id="f2" sourceRef="phase_1" targetRef="phase_2"/>
    <bpmn:sequenceFlow id="f3" sourceRef="phase_2" targetRef="end"/>
  </bpmn:process>
  <bpmndi:BPMNDiagram id="diagram"><bpmndi:BPMNPlane id="plane" bpmnElement="process">
    <bpmndi:BPMNShape id="start_di" bpmnElement="start"><dc:Bounds x="80" y="126" width="36" height="36"/></bpmndi:BPMNShape>
    <bpmndi:BPMNShape id="phase_1_di" bpmnElement="phase_1" isExpanded="false"><dc:Bounds x="172" y="100" width="160" height="88"/></bpmndi:BPMNShape>
    <bpmndi:BPMNShape id="phase_2_di" bpmnElement="phase_2" isExpanded="false"><dc:Bounds x="388" y="100" width="160" height="88"/></bpmndi:BPMNShape>
    <bpmndi:BPMNShape id="end_di" bpmnElement="end"><dc:Bounds x="604" y="126" width="36" height="36"/></bpmndi:BPMNShape>
    <bpmndi:BPMNEdge id="f1_di" bpmnElement="f1"><di:waypoint x="116" y="144"/><di:waypoint x="172" y="144"/></bpmndi:BPMNEdge>
    <bpmndi:BPMNEdge id="f2_di" bpmnElement="f2"><di:waypoint x="332" y="144"/><di:waypoint x="388" y="144"/></bpmndi:BPMNEdge>
    <bpmndi:BPMNEdge id="f3_di" bpmnElement="f3"><di:waypoint x="548" y="144"/><di:waypoint x="604" y="144"/></bpmndi:BPMNEdge>
  </bpmndi:BPMNPlane></bpmndi:BPMNDiagram>
  <bpmndi:BPMNDiagram id="phase_1_diagram"><bpmndi:BPMNPlane id="phase_1_plane" bpmnElement="phase_1">
    <bpmndi:BPMNShape id="role_1_di" bpmnElement="role_1" isHorizontal="true"><dc:Bounds x="80" y="80" width="480" height="144"/></bpmndi:BPMNShape>
    <bpmndi:BPMNShape id="start_1_di" bpmnElement="start_1"><dc:Bounds x="138" y="134" width="36" height="36"/></bpmndi:BPMNShape>
    <bpmndi:BPMNShape id="ask_di" bpmnElement="ask"><dc:Bounds x="230" y="108" width="160" height="88"/></bpmndi:BPMNShape>
    <bpmndi:BPMNShape id="end_1_di" bpmnElement="end_1"><dc:Bounds x="446" y="134" width="36" height="36"/></bpmndi:BPMNShape>
    <bpmndi:BPMNEdge id="i1_di" bpmnElement="i1"><di:waypoint x="174" y="152"/><di:waypoint x="230" y="152"/></bpmndi:BPMNEdge>
    <bpmndi:BPMNEdge id="i2_di" bpmnElement="i2"><di:waypoint x="390" y="152"/><di:waypoint x="446" y="152"/></bpmndi:BPMNEdge>
  </bpmndi:BPMNPlane></bpmndi:BPMNDiagram>
  <bpmndi:BPMNDiagram id="phase_2_diagram"><bpmndi:BPMNPlane id="phase_2_plane" bpmnElement="phase_2">
    <bpmndi:BPMNShape id="role_2_di" bpmnElement="role_2" isHorizontal="true"><dc:Bounds x="80" y="80" width="480" height="144"/></bpmndi:BPMNShape>
    <bpmndi:BPMNShape id="start_2_di" bpmnElement="start_2"><dc:Bounds x="138" y="134" width="36" height="36"/></bpmndi:BPMNShape>
    <bpmndi:BPMNShape id="approve_di" bpmnElement="approve"><dc:Bounds x="230" y="108" width="160" height="88"/></bpmndi:BPMNShape>
    <bpmndi:BPMNShape id="end_2_di" bpmnElement="end_2"><dc:Bounds x="446" y="134" width="36" height="36"/></bpmndi:BPMNShape>
    <bpmndi:BPMNEdge id="i3_di" bpmnElement="i3"><di:waypoint x="174" y="152"/><di:waypoint x="230" y="152"/></bpmndi:BPMNEdge>
    <bpmndi:BPMNEdge id="i4_di" bpmnElement="i4"><di:waypoint x="390" y="152"/><di:waypoint x="446" y="152"/></bpmndi:BPMNEdge>
  </bpmndi:BPMNPlane></bpmndi:BPMNDiagram>
</bpmn:definitions>`;
