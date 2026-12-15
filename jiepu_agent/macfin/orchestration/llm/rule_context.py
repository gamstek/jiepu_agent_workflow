"""Select complete, condition-compatible rule sections for the current question."""
import hashlib
import re
from pathlib import Path

from . import PROTOCOL_SOURCE
from .context_policy import STAGE_TOOLS,rule_eligibility
from .protocol import STAGE_INSTRUCTIONS,RULE_PRIORITIES,legacy_context
from ..core.schemas import Evidence,Stage

RULE_TOPICS=("pmf_fragmentation","glycoside_fragmentation","galloyl_composition",
             "basic_fragmentation","scaffold_comparison","position_limits")
MAX_FILES=6
MAX_FILE_CHARS=4800
MAX_CONTEXT_CHARS=16000


def screen_modification_terms(screen):
    """Read compatible arithmetic options to select knowledge, never a verdict."""
    from ..spectrum.analysis_tools import MOD_ALIASES
    return list(dict.fromkeys(MOD_ALIASES.get(m["name"],m["name"])
        for row in screen["rows"] for option in row.get("composition_options",())
        for m in option.get("modifications",())))


def complete_sections(text,terms,budget):
    blocks=[b.strip() for b in re.split(r"(?m)(?=^#{1,4} )",text) if b.strip()]
    # Headings/paragraphs are atomic: never cut a definition or its conditions
    # at an arbitrary character. Keep selected sections in source order.
    scored=sorted(enumerate(blocks),key=lambda pair:(
        -sum(t.lower() in pair[1].splitlines()[0].lower() for t in terms if t),
        -sum(t.lower() in pair[1].lower() for t in terms if t),pair[0]))
    selected=[];size=0
    for i,block in scored:
        if size+len(block)+(2 if selected else 0)<=budget:
            selected.append((i,block));size+=len(block)+(2 if len(selected)>1 else 0)
    selected.sort()
    return "\n\n".join(b for _,b in selected),[b.splitlines()[0] for _,b in selected],len(selected)<len(blocks)


class RuleRetriever:
    def __init__(self):
        root=Path(__file__).resolve().parents[3]/"skills";self.files=[]
        for path in sorted(root.glob("*/rules/*.md")):
            if any(word in path.stem.lower() for word in ("case","benchmark","database","quantitation")):continue
            text=re.sub(r"(?m)^.*(?:ZGC\d+|TCMNPID\d+).*$","",path.read_text(encoding="utf-8"))
            self.files.append((path.relative_to(root).as_posix(),text))

    def retrieve(self,stage,terms,adduct,capabilities=(),requested_topics=()):
        terms=list(dict.fromkeys(t for t in terms if t));topics=set(requested_topics)&set(RULE_TOPICS)
        joined=" ".join(terms).lower()
        if any(t in joined for t in ("methoxy","甲氧","pmf")):topics.add("pmf_fragmentation")
        if any(t in joined for t in ("galloyl","gallate","没食子")):topics.add("galloyl_composition")
        if any(t in joined for t in ("hexosyl","pentosyl","deoxyhexosyl","glycos","糖")):topics.add("glycoside_fragmentation")
        protocol=STAGE_INSTRUCTIONS[stage]
        result=[(Evidence(evidence_id="rule-protocol-"+hashlib.sha256((stage.value+protocol).encode()).hexdigest()[:12],
            kind="rule",reference=f"{PROTOCOL_SOURCE}#{stage.value}",description="原版有效判谱纪律的阶段化版本"),protocol)]
        terms+=list(topics)
        for topic,term in (("pmf_fragmentation","methoxy"),("glycoside_fragmentation","hexosyl"),("galloyl_composition","galloyl")):
            if topic in topics:terms.append(term)
        eligibility={p:rule_eligibility(p,stage,terms,adduct,capabilities) for p,_ in self.files}
        self.kg_terms = tuple(terms)
        self.kg_capabilities = tuple(capabilities)
        def compatible(path,text):
            if path.startswith("flavonoid-pmf-msms/") and "identification-limits" in path and "pmf_fragmentation" not in topics:return False
            title=text.splitlines()[0] if text else ""
            neg=bool(re.search(r"(?:^|[/_-])neg(?:ative)?(?:[_.-]|$)",path,re.I) or "负离子" in title or "negative" in title.lower())
            pos=bool(re.search(r"(?:^|[/_-])pos(?:itive)?(?:[_.-]|$)",path,re.I) or "正离子" in title or "positive" in title.lower())
            return not (adduct.endswith("+") and neg and not pos or adduct.endswith("-") and pos and not neg)
        eligible=[(p,t) for p,t in self.files if eligibility[p][0] and compatible(p,t)]
        # A combined heading such as 正/负离子 is not negative-only. Keep the
        # historical Markdown selection stable and let KG check each subheading.
        self.kg_mixed_polarity_files = [
            p for p, t in self.files if stage == Stage.SCAFFOLD and eligibility[p][0]
            and re.search(r"(?:正[/、和]?负|负[/、和]?正)离子", t.splitlines()[0] if t else "")
            and not compatible(p, t) and compatible(p, "")
        ]
        priority=[]
        if "pmf_fragmentation" in topics:
            priority += ["flavonoid-pmf-msms/rules/pmf-flavone-dpi.md",
                "flavonoid-pmf-msms/rules/pmf-flavanone-rda.md",
                "flavonoid-pmf-msms/rules/screening-table.md",
                "flavonoid-pmf-msms/rules/identification-limits.md"]
        if "galloyl_composition" in topics:priority.insert(0,"flavonoid-proanthocyanidin-gallate-esi/rules/composition-mass-only.md")
        if "glycoside_fragmentation" in topics:priority.append("flavonoid-glycoside-msms/rules/glycoside-fragmentation.md")
        if "basic_fragmentation" in topics:priority.insert(0,"msms-decode/rules/ch2-basic-rules.md")
        if "scaffold_comparison" in topics:priority.append("flavonoid-glycoside-msms/rules/subclass-diagnostic-ions.md")
        if "position_limits" in topics:priority.append("flavonoid-pmf-msms/rules/identification-limits.md")
        priority=list(dict.fromkeys(priority+list(RULE_PRIORITIES[stage])))
        rank={p:i for i,p in enumerate(priority)}
        def score(item):
            path,text=item
            return (rank.get(path,len(rank)),-sum(min((path+text).lower().count(t.lower()),4) for t in terms if t),path)
        ordered=sorted(eligible,key=score);injected=[];remaining=MAX_CONTEXT_CHARS;deferred=[]
        for path,text in ordered:
            if len(injected)>=MAX_FILES or remaining<200:
                deferred.append(dict(path=path,reason="阶段上下文预算"));continue
            excerpt,headings,omitted=complete_sections(text,terms,min(MAX_FILE_CHARS,remaining))
            if not excerpt:
                deferred.append(dict(path=path,reason="无完整规则段能装入本轮预算"));continue
            rid="rule-"+hashlib.sha256((path+text).encode()).hexdigest()[:16]
            result.append((Evidence(evidence_id=rid,kind="rule",reference="skills/"+path,description=path),excerpt))
            injected.append(dict(skill=path.split('/')[0],path="skills/"+path,evidence_id=rid,
                reason="当前候选/问题的优先规则" if path in rank else eligibility[path][1],
                characters=len(excerpt),truncated=omitted,complete_sections=headings,section_boundary_preserved=True))
            remaining-=len(excerpt)
        self.last_selection=dict(stage=stage.value,tool_policy=list(STAGE_TOOLS[stage]),legacy_prompt_sources=legacy_context(stage),
            requested_topics=sorted(topics),injected_rules=injected,deferred_rules=deferred,
            excluded_skills=sorted({p.split('/')[0]+": "+reason for p,(ok,reason) in eligibility.items() if not ok}),
            rule_file_budget=MAX_FILES,excerpt_character_budget=MAX_FILE_CHARS,total_rule_character_budget=MAX_CONTEXT_CHARS)
        return result
