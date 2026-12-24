"""Due log OCEL come li esporterebbe un gestionale, una riga per evento, piu' la verita' a parte."""
import csv,json,os,sys
from collections import defaultdict
B=os.path.expanduser('~/.cache/delir-datasets/'); O=sys.argv[1]
d=json.load(open(B+'ocel-order-management/order-management.json')); obj={o['id']:o for o in d['objects']}
attr=lambda i,n:next((a['value'] for a in obj[i]['attributes'] if a['name']==n),None)
item_order={r['objectId']:o for o,x in obj.items() if x['type']=='orders' for r in x['relationships']}
rows=[];truth=defaultdict(set)
for e in d['events']:
    ids=[r['objectId'] for r in e['relationships']]; its=[i for i in ids if obj[i]['type']=='items']
    by=defaultdict(list)
    for i in its: by[item_order[i]].append(i)
    pk=next((i for i in ids if obj[i]['type']=='packages'),'')
    who=next((i for i in ids if obj[i]['type']=='employees'),'')
    for o,mine in by.items():
        v=round(sum(float(attr(i,'price')) for i in mine),2)
        rows.append((o,e['type'],e['time'][:19],who,f'{v:.2f}',f"{float(attr(o,'price')):.2f}"))
        if e['type']=='send package':
            for i in mine: truth[o].add((f"{float(attr(i,'price')):.2f}",f'{v:.2f}'))
rows.sort(key=lambda r:r[2])
w=csv.writer(open(O+'/ordini-cliente.csv','w')); w.writerow(['order','activity','timestamp','employee','goods_value','order_value']); w.writerows(rows)
print('ordini',len(rows))
d=json.load(open(B+'ocel-procure-to-pay/procure_to_pay.json')); obj={o['id']:o for o in d['objects']}

def at(i,name,when):
    vals=[(a['time'][:19],a['value']) for a in obj[i]['attributes'] if a['name'].startswith(name) and str(a['value'])]
    vals.sort(); return next((v for t,v in reversed(vals) if t<=when), vals[0][1] if vals else '')
ev=[(e['type'],e['time'][:19],[r['objectId'] for r in e['relationships']],{a['name']:a['value'] for a in e['attributes']}) for e in d['events']]
# caso = ordine d'acquisto; una fattura che copre piu' ordini sta sul primo
gr_po={r['objectId']:None for o in obj.values() for r in o.get('relationships',[]) }
gr_po={i:r['objectId'] for i,o in obj.items() if o['type']=='goods receipt' for r in o.get('relationships',[]) if obj[r['objectId']]['type']=='purchase_order'}
def pos(ids): return sorted({i if obj[i]['type']=='purchase_order' else gr_po.get(i) for i in ids if obj[i]['type'] in('purchase_order','goods receipt')}-{None})
q={i:o for o,x in obj.items() if x['type']=='quotation' for i in [r['objectId'] for r in x.get('relationships',[]) if obj[r['objectId']]['type']=='purchase_order']}
rows=[];ins=collections.Counter() if 0 else {}
for t,when,ids,a in ev:
    case=next((q[p] for p in pos(ids) if p in q), next((i for i in ids if obj[i]['type']=='quotation'),None))
    if not case: continue
    inv=next((i for i in ids if obj[i]['type']=='invoice receipt'),''); pay=next((i for i in ids if obj[i]['type']=='payment'),'')
    v=at(pay,'Amount',when) if t=='Execute Payment' else at(inv,'Credit',when) if t=='Create Invoice Receipt' else ''
    rows.append((case,t,when,a.get('resource',''),inv.split(':')[-1],v))
rows=sorted(set(rows),key=lambda r:r[2]); w=csv.writer(open(O+'/acquisti.csv','w')); w.writerow(['case','activity','timestamp','user','invoice','amount']); w.writerows(rows)
from collections import Counter
print('acquisti',len(rows),Counter(r[1] for r in rows)); c=defaultdict(list)
for r in rows: 
    if r[1] in('Create Invoice Receipt','Execute Payment'): c[r[0]].append(r[1:])
for k in list(c)[:6]: print(k,c[k])
