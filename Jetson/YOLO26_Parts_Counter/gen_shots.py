"""Generate the guided shot list (shots.csv) for the YOLO26 parts dataset.

Each step changes 1-4 parts, so you only move a few parts between photos.
Edit BTN / MAG to match the parts you own. Pink buttons are held out on purpose (unseen-colour test).
"""
import csv, random, collections
random.seed(20261220)
BTN = {"blue":6,"yellow":6,"green":4,"orange":2,"darkpink":2,"red":2}   # pink x3 held out (never in training)
MAG = {"yellow":5,"blue":8,"green":5}
EN = {"blue":"blue","yellow":"yellow","green":"green","orange":"orange","darkpink":"dark pink","red":"red"}
KEYS = [("button",c) for c in BTN] + [("magnet",c) for c in MAG]
INV = {("button",c):n for c,n in BTN.items()} | {("magnet",c):n for c,n in MAG.items()}
def name(k): return f"{EN[k[1]]} {k[0]}"
ARR = ["spread them out","gather in the middle (not touching)","line them up near the plate edge",
       "scatter at random","make two groups","turn the plate a little, mix the parts","mix the parts"]
ARR_TOUCH = ["all parts touching","make a tight cluster","line them up side by side, touching",
             "same colours next to each other, touching","red, dark pink and orange touching each other"]
ARR_EDGE = ["slide the plate to the LEFT edge (half out of frame)","slide the plate to the RIGHT edge (half out of frame)",
            "slide the plate to the TOP edge (a little out)","slide the plate to the BOTTOM edge (a little out)",
            "hold the plate edge (hand visible)","hand above the plate, not covering parts",
            "push the plate into the frame by hand (half in)"]
def step(state, allowed, lo, hi, kmax=4):
    t=dict(state)
    # first force out disallowed kinds gradually
    bad=[k for k in KEYS if k[0] not in allowed and t[k]>0]
    changes=random.randint(1,kmax)
    for _ in range(changes):
        tot=sum(t.values())
        if bad:
            k=random.choice(bad); t[k]-=1; bad=[k for k in KEYS if k[0] not in allowed and t[k]>0]; continue
        can_add=[k for k in KEYS if k[0] in allowed and t[k]<INV[k]]
        can_rm=[k for k in KEYS if t[k]>0]
        if tot<lo or (tot<hi and random.random()<0.55 and can_add):
            if can_add: k=random.choice(can_add); t[k]+=1
        elif can_rm:
            k=random.choice(can_rm); t[k]-=1
    return t
rows=[]; state={k:0 for k in KEYS}; n=0
def add(block, target, arr, plate="yes", truth_ok=True):
    global n, state
    n+=1
    plus=[f"{target[k]-state[k]} {name(k)}" for k in KEYS if target[k]>state[k]]
    minus=[f"{state[k]-target[k]} {name(k)}" for k in KEYS if target[k]<state[k]]
    change=[]
    if plus: change.append("ADD: "+", ".join(plus))
    if minus: change.append("REMOVE: "+", ".join(minus))
    if not change: change.append("No part changes")
    content=", ".join(f"{target[k]} {name(k)}" for k in KEYS if target[k]) or "empty"
    row={"shot":n,"block":block,"plate":plate,"truth_ok":int(truth_ok),
         "change":" | ".join(change),"arrange":arr,"content":content}
    for k in KEYS: row[f"{k[0]}_{k[1]}"]=target[k]
    rows.append(row); state=dict(target)
# A: buttons only, grow then vary
t={k:0 for k in KEYS}; t[("button","blue")]=3; t[("button","yellow")]=2
add("A",t,"spread them out")
for i in range(39): add("A",step(state,{"button"},4,22),random.choice(ARR))
for i in range(45): add("C",step(state,{"button","magnet"},8,30),random.choice(ARR))
for i in range(25): add("B",step(state,{"magnet"},3,15,kmax=5),random.choice(ARR))
for i in range(15):
    t=step(state,{"button","magnet"},8,25)
    opts=ARR_TOUCH if (t[("button","red")] and t[("button","darkpink")] and t[("button","orange")]) else ARR_TOUCH[:4]
    if i in (5,11):  # make sure the hard colour trio appears together
        for c in ("red","darkpink","orange"): t[("button",c)]=max(t[("button",c)],1)
        opts=ARR_TOUCH[4:]
    add("D",t,random.choice(opts))
for i in range(15):
    t=state if i%3 else step(state,{"button","magnet"},6,20)
    add("E",t,random.choice(ARR_EDGE),truth_ok=False)
for i in range(10):
    add("G",step(state,{"button","magnet"},5,20),
        random.choice(["NO plate: spread the parts on the table","NO plate: make a cluster on the table"]),plate="no")
empty={k:0 for k in KEYS}
for arr,pl in [("Remove everything. EMPTY plate, centred","yes"),("EMPTY plate, moved to the edge","yes"),("EMPTY plate + hand visible","yes"),
               ("NO plate, empty table","no"),("NO plate, hand only","no"),("TWO empty plates side by side (if they fit)","yes"),
               ("EMPTY plate, rotated","yes"),("NO plate, empty table (second shot)","no"),("EMPTY plate, centred (second shot)","yes"),
               ("EMPTY plate + hand above","yes")]:
    add("F",empty,arr,plate=pl)
with open("shots.csv","w",newline="",encoding="utf-8") as f:
    w=csv.DictWriter(f,fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)
tot=collections.Counter(); per=collections.Counter(); moves=[]
prev={k:0 for k in KEYS}
for r in rows:
    cur={k:r[f"{k[0]}_{k[1]}"] for k in KEYS}
    moves.append(sum(abs(cur[k]-prev[k]) for k in KEYS)); prev=cur
    if r["truth_ok"]:
        for k in KEYS: tot[k[0]]+=cur[k]; per[k]+=cur[k]
print(len(rows),"shots; boxes:",dict(tot)); print("moves per shot: max",max(moves[1:]),"avg",round(sum(moves[1:])/len(moves[1:]),1))
print({f"{k[0][0]}-{k[1]}":v for k,v in per.items()})
for r in rows[:3]+rows[39:42]+rows[84:87]+rows[109:111]: print(r["shot"],r["block"],r["change"],"//",r["arrange"],"//",r["content"])
