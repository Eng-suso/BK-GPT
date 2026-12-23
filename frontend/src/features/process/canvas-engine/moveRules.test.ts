import { describe, expect, it } from "vitest";
import { canMoveElements, moveTarget, restInLane } from "./moveRules";
import { businessObject, type CanvasElement } from "./types";

const shape = (id:string,type:string,parent?:CanvasElement):CanvasElement => ({id,type,parent,businessObject:businessObject(type,{id}),x:60,y:20,width:40,height:40});
function graph() {
  const root=shape("root","bpmn:Process"), pool={...shape("pool","bpmn:Participant",root),x:0,y:100,width:600,height:300};
  const a=shape("a","bpmn:Task",root), b={...shape("b","bpmn:Task",root),x:200};
  const edge={...shape("flow","bpmn:SequenceFlow",root),source:a,target:b,waypoints:[{x:100,y:40},{x:200,y:40}]};
  return {root,pool,a,b,edge,elements:[root,pool,a,b,edge]};
}
describe("subgraph pool adoption",()=>{
  it("keeps the current parent when hovering a node or an invalid drop target",()=>{
    const {root,a,b,edge,elements}=graph();
    expect(moveTarget([a],b,elements,{x:150,y:0})).toBe(root);
    expect(moveTarget([a],edge,elements,{x:150,y:0})).toBe(root);
  });
  it("keeps an external label movable within its graphical parent",()=>{
    const {root,a,b,elements}=graph();
    const label={...shape("a_label","label",root),labelTarget:a};
    expect(moveTarget([label],b,[...elements,label],{x:30,y:0})).toBe(root);
  });
  it.each(["bpmn:Task", "bpmn:StartEvent", "bpmn:ExclusiveGateway", "bpmn:TextAnnotation"])("keeps a %s movable across another element", type=>{
    const {root,b,edge,elements}=graph();
    const moving=shape("moving",type,root);
    expect(moveTarget([moving],b,[...elements,moving],{x:150,y:0})).toBe(root);
    expect(moveTarget([moving],edge,[...elements,moving],{x:150,y:0})).toBe(root);
  });
  it("allows a complete connected selection, with or without its explicit edge",()=>{
    const {pool,a,b,edge,elements}=graph();
    expect(canMoveElements([a,b],pool,elements,{x:0,y:150})).toBe(true);
    expect(canMoveElements([a,b,edge],pool,elements,{x:0,y:150})).toBe(true);
  });
  it("rejects a partial transfer that would leave a sequence flow crossing pools",()=>{
    const {pool,a,elements}=graph();
    expect(canMoveElements([a],pool,elements,{x:0,y:150})).toBe(false);
    expect(moveTarget([a],pool,elements,{x:0,y:150})).toBeUndefined();
  });
  it("supports transfers between lanes and rejects drops outside the destination bounds",()=>{
    const {pool,a,b,elements}=graph();a.parent=pool;b.parent=pool;
    const lane={...shape("lane","bpmn:Lane",pool),x:30,y:100,width:570,height:300};
    expect(canMoveElements([a],lane,elements,{x:0,y:150})).toBe(true);
    expect(canMoveElements([a,b],lane,elements,{x:500,y:150})).toBe(false);
  });
  it("assigns a dropped task to the deepest containing lane even when hover reports the pool",()=>{
    const {pool,a,b,edge,elements}=graph();a.parent=pool;b.parent=pool;
    const lane={...shape("lane","bpmn:Lane",pool),x:30,y:100,width:570,height:300};
    a.x=90;a.y=130;b.x=210;b.y=130;
    expect(moveTarget([a],pool,[...elements,lane],{x:0,y:0})).toBe(lane);
    expect(moveTarget([a],b,[...elements,lane],{x:0,y:0})).toBe(lane);
    expect(edge.waypoints).toHaveLength(2);
  });
  it("does not let a pool become its own descendant or merge message-flow endpoints",()=>{
    const {root,pool,a,b,edge,elements}=graph();a.parent=pool;
    const other={...pool,id:"other",parent:root};b.parent=other;edge.type="bpmn:MessageFlow";
    expect(canMoveElements([a],other,elements,{x:0,y:150})).toBe(false);
    expect(canMoveElements([pool],pool,elements)).toBe(false);
  });
  it("keeps process work inside a participant when the diagram root is a collaboration",()=>{
    const {root,pool,a,b,elements}=graph();root.type="bpmn:Collaboration";a.parent=pool;b.parent=pool;
    expect(canMoveElements([a,b],root,elements,{x:0,y:0})).toBe(false);
  });
});

describe("a drop across the border of two lanes",()=>{
  const lane=(id:string,y:number)=>({...shape(id,"bpmn:Lane"),x:0,y,width:600,height:120});
  const upper=lane("upper",0),lower=lane("lower",120),task={...shape("task","bpmn:Task",upper),x:60,y:20,width:160,height:80},elements=[upper,lower,task];
  it("rests whole in the lane that holds its middle",()=>{
    expect(restInLane([task],elements,{x:60,y:30})).toEqual({x:60,y:12});
    expect(moveTarget([task],upper,elements,{x:60,y:12})).toBe(upper);
    const below=restInLane([task],elements,{x:60,y:70});
    expect(below).toEqual({x:60,y:108});
    expect(moveTarget([task],upper,elements,below)).toBe(lower);
  });
  it("stays where it is dropped when it already fits, or falls outside every lane",()=>{
    expect(restInLane([task],elements,{x:60,y:10})).toEqual({x:60,y:10});
    expect(restInLane([task],elements,{x:60,y:900})).toEqual({x:60,y:900});
  });
  it("leaves groups and notes across the lanes they comment on",()=>{
    for(const type of ["bpmn:Group","bpmn:TextAnnotation"]) expect(restInLane([{...task,type}],elements,{x:60,y:70})).toEqual({x:60,y:70});
  });
  it("does not move twice what it has already put to rest",()=>{
    const once=restInLane([task],elements,{x:-90,y:30});
    expect(restInLane([task],elements,once)).toEqual(once);
  });
});
