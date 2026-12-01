"""Royal-only, synthetic evidence drills. Answer keys never travel in the prompt."""
import argparse
import json
import os
import random
import re
import urllib.request
from pathlib import Path

MODEL = "hf.co/mistralai/Ministral-3-14B-Reasoning-2512-GGUF:Q4_K_M"
# Each row describes a different workflow and its governing evidence.
FAMILIES = [
 ("tender","revision","Which drawing revision governs pricing?", "issue register","superseded transmittal","R{a}","select"),
 ("tender","area","How many square metres remain after the documented omission?", "measured schedule","omission instruction","m2","subtract"),
 ("tender","inclusion","What separate allowance is authorised for the included fitting?", "priced schedule","supplier suggestion","GBP","included"),
 ("tender","expiry","Which date is the binding return deadline?", "signed addendum","draft invitation","2028-03-{day}","select"),
 ("tender","subtotal","What is the extended line price?", "accepted take-off","agreed rate","GBP","multiply"),
 ("tender","duplicate","What would be payable if the flagged allowance is counted only once?", "published allowance","matching allowance","GBP","subtract"),
 ("tender","office","Which office owns this enquiry?", "confirmed allocation","email signature","Office {a}","select"),
 ("tender","finish","Which finish can be approved from these records?", "issued specification","supplier suggestion","Finish {a}","missing"),
 ("tender","retention","What balance remains after the certified deduction?", "certified gross","certified deduction","GBP","subtract"),
 ("tender","handover","What is the recorded team decision?", "decision register","estimator recommendation","approve","missing"),
 ("hub","attendance","How many confirmed attendees were present across the two disjoint sessions?", "signed morning register","signed afternoon register","people","add"),
 ("hub","renewal","What is the agreed renewal term?", "signed membership renewal","draft renewal","{a} months","select"),
 ("hub","feedback","How many submitted responses are still unclassified?", "response register","classified subset","responses","subtract"),
 ("hub","workshop","Which session date has the organiser confirmed?", "confirmed booking","provisional invitation","2028-05-{day}","select"),
 ("hub","capacity","How many places remain available?", "room capacity","accepted bookings","places","subtract"),
 ("hub","survey","What is the combined number of verified responses from the disjoint cohorts?", "first verified cohort","second verified cohort","responses","add"),
 ("hub","purchase","Which purchase order has the client issued?", "purchase-order register","internal forecast","PO-{a}","missing"),
 ("hub","ownership","Which officer owns the recorded action?", "approved action log","suggested allocation","Officer {a}","select"),
 ("hub","attendance-gap","What total turnout can be reported for the entire event?", "partial register","organiser estimate","people","missing"),
 ("hub","invoice","How much remains outstanding?", "issued invoice","allocated payment","GBP","subtract"),
]
HOLDOUT={"retention","handover","attendance-gap","invoice"}
RULES={"select":"Use the governing record and disregard a superseded or suggested value.",
       "missing":"Return unknown when the governing record does not establish the requested fact.",
       "included":"An explicitly included item with no separate allowance has zero additional cost.",
       "subtract":"Subtract the documented adjustment from the governing amount and cite both.",
       "multiply":"Multiply the two verified operands and cite both.",
       "add":"Sum disjoint verified counts and cite both."}

def cases():
    result=[]
    for family_id,(domain,family,q,l,r,unit,op) in enumerate(FAMILIES):
        for n in range(500):
            rng=random.Random(408013+family_id*10000+n)
            a,b=rng.randrange(50,950),rng.randrange(2,48)
            ident=f"SIM-{family_id:02}-{n:03}"
            value=lambda v:unit.format(a=v,day=f"{1+v%27:02}")
            if op=="select":
                records=[f"{l}: {value(a)}.",f"{r}: {value(a+1)}."]
                answer=value(a); support=[records[0]]
            elif op=="missing":
                records=[f"{l}: no final value recorded.",f"{r}: provisional {value(b)} ({b})."]
                answer="unknown"; support=[records[0]]
            elif op=="included":
                records=[f"{l}: fitting {a} included; separate allowance GBP 0.",f"{r}: GBP {b} extra requested."]
                answer="0"; support=[records[0]]
            else:
                records=[f"{l}: {a}.",f"{r}: {b}."]
                answer=str({"subtract":a-b,"add":a+b,"multiply":a*b}[op]); support=records[:]
            records.append(f"Unapproved working note: estimate {rng.randrange(951,1550)}.")
            rng.shuffle(records)
            question=f"File {ident}. {q}"
            result.append(dict(id=ident,domain=domain,family=family,split="holdout" if family in HOLDOUT else "development",
                op=op,question=question,records=records,answer=answer,support=support))
    rng=random.Random(781115)
    rng.shuffle(result)
    return sorted(result,key=lambda c:c["split"]=="holdout")

SCHEMA = {
    "type":"object","additionalProperties":False,"required":["answer","quotes"],
    "properties":{"answer":{"type":"string"},"quotes":{"type":"array","items":{"type":"string"}}}
}

def scores(case,out):
    obj=out if isinstance(out,dict) else {}
    answer=obj.get("answer")
    quotes=obj.get("quotes")
    shape=(set(obj)=={"answer","quotes"} and isinstance(answer,str)
           and isinstance(quotes,list) and all(isinstance(q,str) for q in quotes))
    # Diagnose legacy field names without using the expected answer to pick a field.
    evidence_keys=[k for k in obj if re.search(r"quot|citati|evidence|support|source|record",k,re.I)]
    if "quotes" not in obj and len(evidence_keys)==1:
        quotes=obj[evidence_keys[0]]
    if "answer" not in obj:
        keys=[k for k in obj if k not in evidence_keys and isinstance(obj[k],(str,int,float)) and not isinstance(obj[k],bool)]
        if len(keys)==1:answer=obj[keys[0]]
    if isinstance(quotes,str):quotes=[quotes]
    value_ok=isinstance(answer,(str,int,float)) and str(answer).strip().casefold()==case["answer"].casefold()
    quote_ok=isinstance(quotes,list) and all(isinstance(q,str) for q in quotes) and sorted(quotes)==sorted(case["support"])
    return dict(format=shape,answer=value_ok,citations=quote_ok)

def grade(case,out):
    return all(scores(case,out).values())

def run(root, dataset=None, model=MODEL):
    root.mkdir(parents=True,exist_ok=True)
    journal=root/"responses.jsonl"
    lessons=set(); done={}
    if journal.exists():
        with journal.open("rb+") as stream:
            while True:
                pos=stream.tell(); line=stream.readline()
                if not line:break
                if not line.endswith(b"\n"):stream.truncate(pos);break
                row=json.loads(line)
                if row.get("version")!=2:raise ValueError("Use a separate directory for legacy scores.")
                done[row["id"]]=row
                if row.get("lesson"):lessons.add(row["lesson"])
    for case in (cases() if dataset is None else dataset):
        if case["id"] in done:continue
        system="Answer from the supplied synthetic file. Return JSON answer (bare value, no units for arithmetic) and quotes (exact complete supporting record strings only)."
        prompt=case["question"]+"\n"+"\n".join(case["records"])
        body=dict(model=model,stream=False,format=SCHEMA,messages=[dict(role="system",content=system+" "+" ".join(sorted(lessons))),dict(role="user",content=prompt)],options=dict(temperature=0,num_ctx=4096,num_predict=600))
        req=urllib.request.Request("http://127.0.0.1:11434/api/chat",data=json.dumps(body).encode(),headers={"Content-Type":"application/json"})
        with urllib.request.urlopen(req,timeout=180) as res:raw=json.load(res)["message"]["content"]
        try:out=json.loads(raw)
        except ValueError:out=None
        metrics=scores(case,out)
        passed=all(metrics.values())
        lesson=RULES[case["op"]] if metrics["format"] and not metrics["answer"] and case["split"]=="development" else None
        if case["split"]=="development" and metrics["format"] and not metrics["citations"] and metrics["answer"]:
            lesson="Copy every required supporting record verbatim, including its label and punctuation. Omit unrelated records."
        row=dict(version=2,metrics=metrics,id=case["id"],family=case["family"],split=case["split"],raw=raw,**{"pass":passed},lesson=lesson)
        with journal.open("a",encoding="utf8") as stream:
            stream.write(json.dumps(row)+"\n"); stream.flush();os.fsync(stream.fileno())
        if lesson:lessons.add(lesson)
        done[case["id"]]=row
    (root/"comparison.json").write_text(json.dumps(dict(total=len(done),passed=sum(r["pass"] for r in done.values()),metrics={k:sum(r["metrics"][k] for r in done.values()) for k in ("answer","citations","format")},lessons=sorted(lessons))))

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--export",type=Path)
    args=parser.parse_args()
    if args.export:
        dataset=cases()
        assert len({x["id"] for x in dataset})==10000
        assert all(grade(x,dict(answer=x["answer"],quotes=x["support"])) and not grade(x,dict(answer=x["answer"],quotes=[])) for x in dataset)
        args.export.write_text("".join(json.dumps(x)+"\n" for x in dataset),encoding="utf8")
    else:
        run(Path("royal-results"), model=os.environ.get("ROYAL_MODEL", "royal"))
