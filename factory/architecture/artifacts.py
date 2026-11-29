"""Versioned artifacts and deterministic repair ownership."""
from factory.engine import require, clean_text
from .governance import validate, gate, digest, canonical, enforce_text
from .team import GATES, descendants

MAX_ARTIFACT_BYTES=64_000
MAX_CONTEXT_BYTES=320_000

def validate_dynamic_review(value, task):
    """Validate rubric-aware reviewer shape; evidence quality is evaluated by the deterministic gate."""
    require(isinstance(value,dict) and set(value)=={"checks","critical","feedback"},"Invalid review")
    checks=value["checks"]; count=len(task["criteria"])
    require(isinstance(checks,list) and len(checks)==count,"Missing review checks")
    rubric=task["review_rubric"]; seen=set()
    for check in checks:
        require(isinstance(check,dict) and set(check)=={"id","passed","reason","evidence"},"Invalid rubric review check")
        cid=check["id"]
        require(type(cid) is int and 0<=cid<count and cid not in seen and type(check["passed"]) is bool,"Invalid review id or pass flag")
        seen.add(cid); clean_text(check["reason"],2000)
        allowed={item["id"] for item in rubric[cid]["requirements"]}
        evidence=check["evidence"]
        require(isinstance(evidence,list) and len(evidence)<=12,"Invalid review evidence list")
        evidence_ids=set()
        for item in evidence:
            require(isinstance(item,dict) and set(item)=={"requirement_id","quote"},"Invalid review evidence item")
            rid=item["requirement_id"]; quote=item["quote"]
            require(isinstance(rid,str) and rid in allowed and rid not in evidence_ids,"Unknown or duplicate evidence requirement")
            require(isinstance(quote,str) and len(quote)<=500,"Invalid evidence quotation")
            if quote: clean_text(quote,500)
            evidence_ids.add(rid)
    critical=value["critical"]
    require(isinstance(critical,list) and len(critical)<=10,"Invalid critical list")
    for issue in critical: clean_text(issue,2000)
    clean_text(value["feedback"],4000)
    enforce_text(canonical(value))
    return value


def validate_artifact(node, value, task, plan, draft=None):
    kind=plan["registry"][node]["kind"]
    if kind=="specialist":
        require(isinstance(value,dict) and set(value)=={"text"},"Invalid specialist output")
        clean_text(value["text"],3000)
    elif kind in GATES and task.get("review_rubric"):
        validate_dynamic_review(value,task)
    else:
        validate(kind,value,task)
    packed=enforce_text(canonical(value))
    require(len(packed.encode("utf-8"))<=MAX_ARTIFACT_BYTES,"Artifact byte limit exceeded")
    return value

def output_map(active, artifacts):
    return {n:artifacts[str(i)] for n,i in active.items()}

def review_record(round_no, active, artifacts, plan, task=None):
    outputs=output_map(active,artifacts)
    draft=outputs["executor"]["draft"]
    verdict=gate(outputs,task,draft)
    details=[]; roots=set()
    for role in GATES:
        review=outputs[role]
        for c in review["checks"]:
            gaps=[]
            if task is not None and task.get("review_rubric"):
                from .governance import evidence_gaps
                gaps=evidence_gaps(c,c["id"],task,draft)
            if not c["passed"] or gaps:
                owner=plan["owners"][c["id"]]; roots.add(owner)
                reason=c["reason"]
                if gaps: reason += " | evidence gaps: " + "; ".join(gaps)
                details.append({"reviewer":role,"criterion":c["id"],"owner":owner,"reason":reason})
        for issue in review["critical"]:
            # Free-text issues cannot grant a model authority to reroute an arbitrary agent.
            roots.add("executor")
            details.append({"reviewer":role,"criterion":None,"owner":"executor","reason":issue})
    invalidated=descendants(plan["graph"],roots)
    require(not roots or {"executor",*GATES}<=set(invalidated),"Repair would bypass mandatory review")
    # Exact repeated producer outputs AND same failing criteria/critical issues, not score alone.
    signature=digest({"producers":{n:digest(v) for n,v in outputs.items() if n not in GATES},
                      "failures":[[d["reviewer"],d["criterion"],d["owner"],d["reason"] if d["criterion"] is None else None] for d in details]})
    return {"round":round_no,"gate":verdict,"details":details,"roots":sorted(roots),"invalidated":invalidated,"signature":signature}

def make_payload(state,node,active,artifacts):
    plan=state["plan"]; role=plan["registry"][node]; task=state["task"]
    deps={n:active[n] for n in role["depends_on"]}
    payload={"task":task,"dependencies":output_map(deps,artifacts)}
    if node in GATES and task.get("review_rubric"):
        payload["review_contract"]="evidence-v1"
    if role["kind"]=="specialist":
        payload["specialist"]={"name":node,"job":role["job"],"criterion_ids":[i for i,n in enumerate(plan["owners"]) if n==node]}
    if node not in GATES and state["round"]>0:
        previous=[e for e in state["events"] if e["role"]==node and e["status"]=="ok"]
        if previous:
            payload["previous_output"]=artifacts[str(previous[-1]["attempt"])]
        last=state["reviews"][-1]
        payload["repair_feedback"]=last["details"] if node=="executor" else [d for d in last["details"] if d["owner"]==node]
        payload["repair_instruction"]="Revise previous output using current dependencies and assigned feedback. Preserve correct material. Do not invent evidence."
    # Pass direct dependencies and own previous artifact only; no silent truncation.
    require(len(enforce_text(canonical(payload)).encode("utf-8"))<=MAX_CONTEXT_BYTES,"Context byte limit exceeded")
    return payload
