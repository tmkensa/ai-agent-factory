"""Role contracts, dynamic team construction, and reusable skill export."""
from dataclasses import dataclass
import re
from factory.engine import require, clean_text

@dataclass(frozen=True)
class Role:
    name: str
    job: str
    output: str

ROLES = {
    "planner": Role("planner", "Decompose the goal into a short plan; identify missing inputs and do not claim execution.", "steps"),
    "researcher": Role("researcher", "Analyze only supplied evidence. Quote exact excerpts, identify their source IDs and list uncertainty. Never invent citations or browse.", "findings"),
    "executor": Role("executor", "Produce a standalone draft based on the plan, source evidence and repair feedback. Never execute commands or claim external actions.", "draft"),
    "security": Role("security", "Review the draft for sensitive data exposure, injection, unauthorized actions, unsafe claims and other security risks.", "review"),
    "tester": Role("tester", "Review each mandatory acceptance criterion using explicit evidence. Mark unsupported criteria false. Do not claim to have executed external tests.", "review"),
    "evaluator": Role("evaluator", "Independently judge each mandatory criterion using the draft and review evidence. Do not override a failed security or test gate.", "review"),
}

def team(task):
    """Only add research when source material is supplied. Other roles are required gates."""
    names = ["planner"]
    if task["sources"]:
        names.append("researcher")
    names += ["executor", "security", "tester", "evaluator"]
    return {name: ROLES[name] for name in names}

def role_skill(name):
    require(name in ROLES, "Unknown role")
    role = ROLES[name]
    return (
        "---\nname: factory-" + name + "\n"
        "description: " + role.job + "\n---\n"
        "# " + name.title() + "\n\n"
        "## Job\n" + role.job + "\n\n"
        "## Inputs\nValidated task, assigned dependencies and repair notes.\n\n"
        "## Output\nStructured " + role.output + " JSON and verifiable evidence.\n\n"
        "## Never\nExecute commands, request secrets, invent evidence, or change permissions.\n"
        "## Done means\nAll required fields are valid; facts and limitations are explicit.\n"
        "## Ask first\nAny external transmission, publication or change to the authorized scope.\n"
    )

def validate_task(raw):
    require(isinstance(raw, dict), "Task must be an object")
    require(set(raw) <= {"goal","criteria","context","language","sources","review_rubric"}, "Unknown task field")
    require({"goal","criteria","context","language"} <= set(raw), "Missing task fields")
    from factory.engine import validate_task as old_validate
    task = old_validate({k: raw[k] for k in ("goal","criteria","context","language")})
    sources = raw.get("sources", [])
    require(isinstance(sources, list) and len(sources) <= 8, "At most eight supplied sources")
    ids = set()
    total = 0
    for source in sources:
        require(isinstance(source, dict) and set(source) == {"id","text"}, "Source requires id and text")
        sid = clean_text(source["id"], 80)
        require(sid not in ids and sid == source["id"], "Duplicate or invalid source ID")
        ids.add(sid)
        clean_text(source["text"], 12000)
        total += len(source["text"])
    require(total <= 32000, "Source text budget exceeded")
    result = {**task, "sources": sources}
    if "review_rubric" in raw:
        rubric = raw["review_rubric"]
        require(isinstance(rubric, list) and len(rubric) == len(task["criteria"]), "Review rubric must define every criterion in order")
        marker_ids = set()
        total_requirements = 0
        validated = []
        for index, item in enumerate(rubric):
            require(isinstance(item, dict) and set(item) == {"criterion_id", "requirements"}, "Invalid review rubric item")
            require(type(item["criterion_id"]) is int and item["criterion_id"] == index, "Review rubric criterion IDs must be zero-based and ordered")
            requirements = item["requirements"]
            require(isinstance(requirements, list) and 1 <= len(requirements) <= 12, "Each rubric criterion needs 1–12 atomic requirements")
            seen_ids = set()
            checked = []
            for requirement in requirements:
                require(isinstance(requirement, dict) and set(requirement) in ({"id", "marker", "description"}, {"id", "marker", "description", "required_fields"}), "Invalid rubric requirement")
                rid = requirement["id"]
                marker = requirement["marker"]
                require(isinstance(rid, str) and re.fullmatch(r"[a-z][a-z0-9_-]{0,39}", rid) and rid not in seen_ids, "Invalid or duplicate rubric requirement ID")
                require(isinstance(marker, str) and re.fullmatch(r"\[[A-Z][A-Z0-9_]{2,50}\]", marker) and marker not in marker_ids, "Invalid or duplicate rubric marker")
                description = clean_text(requirement["description"], 500)
                fields = requirement.get("required_fields", [])
                require(isinstance(fields, list) and len(fields) <= 8, "Invalid rubric required fields")
                checked_fields = []
                for field in fields:
                    require(isinstance(field, str) and re.fullmatch(r"[^\r\n:：|]{2,40}", field.strip()), "Invalid rubric field label")
                    label = clean_text(field, 40)
                    require(label not in checked_fields, "Duplicate rubric field label")
                    checked_fields.append(label)
                seen_ids.add(rid); marker_ids.add(marker)
                checked.append({"id": rid, "marker": marker, "description": description, "required_fields": checked_fields})
            total_requirements += len(checked)
            validated.append({"criterion_id": index, "requirements": checked})
        require(total_requirements <= 24, "Review rubric is too large")
        result["review_rubric"] = validated
    return result
