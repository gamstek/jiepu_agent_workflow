"""Offline acceptance checks for the S3 short-packet layout."""

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from macfin.orchestration.scaffold.legacy_scaffold_table import (
    factor_scaffold_tables, pack_scaffold_short_context, scaffold_short_decoder, unpack_scaffold_short_context,
)
from macfin.orchestration.llm.model_client import (
    EVIDENCE_FIRST_INSTRUCTIONS, S3_RULE_EXECUTION_INSTRUCTIONS, normalize_scaffold_response_schema,
)
from macfin.orchestration.core.real_nodes import ScaffoldChoice, ScaffoldKGChoice
from macfin.orchestration.scaffold.scaffold_prompt_layout import S3LayoutError, render_s3_prompt, unpack_s3_layout


SCHEMA_MARKER = "\nJSON Schema:\n"
ROUND_FIELDS = ["review_question", "review_targets"]
SHARED = [{"source": "规则中文原文", "condition": ["负离子", "同一前体"], "exceptions": ["共用信号"]}]


def dump(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def wire_sample(peak_id="p0009", target="target-X"):
    return dict(fact_card_ref=f"spectrum-{peak_id}", review_targets=[target],
                task="scaffold_evidence_first", peaks=[dict(mz="123.0120", peak_id=peak_id)],
                rules=[dict(evidence_id="rule-a", text="本包规则与反例原文")],
                review_question="核对本轮峰归属", unrecognized={"z": ["β", "α", "β"], "a": None})


def render(wire, *, shared=None, model=ScaffoldChoice, flags=(), round_fields=()):
    return render_s3_prompt(fixed=EVIDENCE_FIRST_INSTRUCTIONS,
                            schema=normalize_scaffold_response_schema(model.model_json_schema()),
                            shared=[] if shared is None else shared, wire=wire,
                            decoder=scaffold_short_decoder(wire) if "scaffold_short_tables" in wire else "",
                            flags=list(flags), round_fields=list(round_fields))


@pytest.mark.parametrize("with_kg", [False, True])
def test_only_spectrum_changes_after_the_shared_prefix_and_round_changes_last(with_kg):
    shared = SHARED if with_kg else []
    model = ScaffoldKGChoice if with_kg else ScaffoldChoice
    base = wire_sample()
    other_spectrum = wire_sample(peak_id="p0010")
    other_round = wire_sample(target="target-Y")
    saved = dump([shared, base, other_spectrum, other_round])

    system, first, meta = render(base, shared=shared, model=model, round_fields=ROUND_FIELDS)
    system_other, second, _ = render(other_spectrum, shared=shared, model=model, round_fields=ROUND_FIELDS)
    system_round, third, _ = render(other_round, shared=shared, model=model, round_fields=ROUND_FIELDS)
    assert system == system_other == system_round
    assert "规则中文原文" not in system and "本包规则与反例原文" not in system
    knowledge = {"shared_knowledge": shared} if with_kg else {"rules": base["rules"]}
    prefix = dump({"task": base["task"], **knowledge})[:-1]
    assert os.path.commonprefix([first, second]) == prefix + ',"fact_card_ref":"spectrum-p00'
    assert os.path.commonprefix([first, third]) == first.rsplit("X", 1)[0]
    assert list(json.loads(first))[-2:] == ROUND_FIELDS
    assert "unrecognized" in json.loads(first)
    assert not ({"version", "wire_keys", "schema_sha256", "payload_sha256"} & json.loads(first).keys())
    assert dump(unpack_s3_layout(first, json.loads(dump(meta)))) == dump([shared, base])
    assert dump([shared, base, other_spectrum, other_round]) == saved


def test_empty_rules_remain_explicit_and_absent_rules_stay_absent():
    wire = dict(wire_sample(), rules=[])
    _, user, meta = render(wire)
    assert list(json.loads(user))[:2] == ["task", "rules"]
    assert dump(unpack_s3_layout(user, meta)) == dump([[], wire])
    del wire["rules"]
    _, user, meta = render(wire)
    assert "rules" not in json.loads(user)
    assert dump(unpack_s3_layout(user, meta)) == dump([[], wire])


def test_schema_groups_use_full_content_and_canonical_objects_without_sorting_arrays():
    wire = wire_sample()
    systems = []
    digests = []
    for model in (ScaffoldChoice, ScaffoldKGChoice):
        schema = normalize_scaffold_response_schema(model.model_json_schema())
        system, _, meta = render(wire, model=model)
        reordered = dict(reversed(list(schema.items())))
        assert render_s3_prompt(fixed=EVIDENCE_FIRST_INSTRUCTIONS, schema=reordered, shared=[],
                                wire=wire, decoder="", flags=[], round_fields=[])[0] == system
        assert json.loads(system.rsplit(SCHEMA_MARKER, 1)[1]) == schema
        assert schema["title"] == "ScaffoldChoice"
        assert ("kg_observation_reviews" in schema["properties"]) == (model is ScaffoldKGChoice)
        systems.append(system)
        digests.append(meta["schema_sha256"])
    assert systems[0] != systems[1]
    assert digests[0] != digests[1]


def relation_packet():
    packet = wire_sample()
    observations = []
    relations = []
    for index in range(1, 61):
        peak_id = f"p{index:04d}"
        target_peak, target_fragment = ("p0061", "ff61") if index <= 30 else ("p0062", "ff62")
        loss_id, candidate_id = f"loss{index}", f"floss-{index:012x}"
        observation = dict(observation_id=loss_id, from_peak_id=peak_id, to_peak_id=target_peak,
                           delta_da=f"{index}.02999999999997", match_status="no_match")
        if index % 4 == 0:
            observation.update(match_status="available", library_match_formulas=["CO", "CO"])
        observations.append(observation)
        relations.append(dict(candidate_id=candidate_id, observation_id=loss_id, formula_candidate_id="f1",
                              from_fragment_id=f"ff{index}", to_fragment_id=target_fragment, loss_formula="CO",
                              exact_mass="27.994900" if index % 2 else "27.9949", error_mda=f"0.015000000{index}",
                              library_match_status=observation["match_status"], source_kind="fragment",
                              assignment_fields=dict(peak_id=target_peak, fragment_candidate_id=target_fragment,
                                                     loss_candidate_id=candidate_id, loss_observation_id=loss_id,
                                                     explanation_basis="composition_relation", region="unknown")))
    fragments = [dict(candidate_id=f"ff{index}", formula_candidate_id="f1", peak_id=f"p{index:04d}")
                 for index in range(1, 63)]
    packet.update(observations=observations, strict_relations=relations, fragments=fragments,
                  strong_peak_coverage=[],
                  observation_defaults={"precursor_hypothesis_id": "h1"},
                  strict_relation_defaults={"precursor_hypothesis_id": "h1"},
                  program_rule_execution={"checks": []})
    return packet


def test_table_groups_follow_the_actual_recipe_and_leave_the_system_stable():
    original = relation_packet()
    plain = pack_scaffold_short_context(original)
    grouped = json.loads(dump(plain))
    assert "grouped_relations" in factor_scaffold_tables(grouped, review=False)
    messages = []
    for wire in (plain, grouped):
        saved = dump(wire)
        system, user, meta = render(wire, model=ScaffoldKGChoice, flags=[S3_RULE_EXECUTION_INSTRUCTIONS],
                                    round_fields=ROUND_FIELDS)
        serialized = json.loads(user)
        assert list(serialized)[:4] == ["task", "rules", "decoder", "flags"]
        assert serialized["decoder"] == scaffold_short_decoder(wire)
        assert serialized["flags"] == [S3_RULE_EXECUTION_INSTRUCTIONS]
        assert S3_RULE_EXECUTION_INSTRUCTIONS not in system
        assert ("strict_relations.groups" in serialized["decoder"]) == (wire is grouped)
        assert dump(unpack_s3_layout(user, meta)) == dump([[], wire])
        assert dump(unpack_scaffold_short_context(unpack_s3_layout(user, meta)[1])) == dump(original)
        assert dump(wire) == saved
        messages.append((system, user))
    assert messages[0][0] == messages[1][0]
    assert messages[0][1] != messages[1][1]
    with pytest.raises(S3LayoutError, match="decoder does not match"):
        render_s3_prompt(fixed="fixed", schema={}, shared=[], wire=grouped,
                         decoder=scaffold_short_decoder(plain), flags=[], round_fields=[])


@pytest.mark.parametrize("name", ["shared_knowledge", "decoder", "flags"])
def test_layout_field_collisions_fail_even_if_that_section_would_be_omitted(name):
    with pytest.raises(S3LayoutError, match="collides"):
        render(dict(wire_sample(), **{name: []}))


@pytest.mark.parametrize("fields", [["task"], ["rules"], ["unknown"], ["review_targets", "review_targets"]])
def test_ambiguous_round_fields_fail(fields):
    with pytest.raises(S3LayoutError, match="round field"):
        render(wire_sample(), round_fields=fields)


def test_unsupported_task_and_lossy_json_are_rejected():
    with pytest.raises(S3LayoutError, match="evidence_first"):
        render(dict(wire_sample(), task="json_format_repair"))
    with pytest.raises(S3LayoutError, match="restore"):
        render(dict(wire_sample(), unrecognized=[("a", "b")]))
    with pytest.raises(S3LayoutError, match="JSON-compatible"):
        render(dict(wire_sample(), unrecognized=float("nan")))


def test_unpack_rejects_wrong_version_keys_order_and_modified_evidence():
    _, user, meta = render(wire_sample(), shared=SHARED)
    with pytest.raises(S3LayoutError, match="version"):
        unpack_s3_layout(user, dict(meta, version="future"))
    with pytest.raises(S3LayoutError, match="fields"):
        unpack_s3_layout(user, dict(meta, wire_keys=meta["wire_keys"][:-1]))
    with pytest.raises(S3LayoutError, match="original packet"):
        unpack_s3_layout(user, dict(meta, wire_keys=list(reversed(meta["wire_keys"]))))
    with pytest.raises(S3LayoutError, match="original packet"):
        unpack_s3_layout(user.replace("123.0120", "123.0121"), meta)
    with pytest.raises(S3LayoutError, match="Duplicate key"):
        unpack_s3_layout(user.replace('"mz":', '"mz":0,"mz":'), meta)


def run_with_hash_seed(script, seed, data=None):
    return subprocess.run([sys.executable, "-B", "-X", "utf8", "-c", script],
                          cwd=Path(__file__).resolve().parents[2],
                          env=dict(os.environ, PYTHONHASHSEED=str(seed)), check=True,
                          input=dump(data).encode("utf-8"), capture_output=True, timeout=30).stdout


def test_messages_are_byte_identical_in_independent_processes_for_the_same_input():
    wire = pack_scaffold_short_context(relation_packet())
    factor_scaffold_tables(wire, review=False)
    script = """
import json
import sys
from macfin.orchestration.scaffold.legacy_scaffold_table import scaffold_short_decoder
from macfin.orchestration.llm.model_client import EVIDENCE_FIRST_INSTRUCTIONS, normalize_scaffold_response_schema
from macfin.orchestration.core.real_nodes import ScaffoldKGChoice
from macfin.orchestration.scaffold.scaffold_prompt_layout import render_s3_prompt
shared, wire, rounds = json.load(sys.stdin)
schema = normalize_scaffold_response_schema(ScaffoldKGChoice.model_json_schema())
system, user, _ = render_s3_prompt(fixed=EVIDENCE_FIRST_INSTRUCTIONS, schema=schema, shared=shared, wire=wire,
                                  decoder=scaffold_short_decoder(wire), flags=[], round_fields=rounds)
sys.stdout.buffer.write(json.dumps([system, user], ensure_ascii=False).encode('utf-8'))
"""
    data = [SHARED, wire, ROUND_FIELDS]
    assert run_with_hash_seed(script, 0, data) == run_with_hash_seed(script, 20261211, data)


def test_upstream_repeated_losses_are_the_only_seed_dependent_path_field():
    # The 431d0d5 Counter is populated from sets. If the producer later sorts the
    # repeated formulas, both outputs should converge without changing this layout.
    script = """
import json
from macfin.orchestration.spectrum.analysis_tools import fragment_relationships
from macfin.orchestration.scaffold.scaffold_prompt_layout import render_s3_prompt, unpack_s3_layout
formulas = ['CO', 'CO2', 'H2O', 'CH2', 'C2H2', 'CH2O']
losses = [dict(observation_id=f'loss{i}', from_peak_id=source, to_peak_id=target, delta_da='18',
               match_status='available', matches=[dict(formula=formula) for formula in formulas])
          for i, (source, target) in enumerate([(None, 'p0001'), ('p0001', 'p0002')], 1)]
paths = fragment_relationships(losses)['paths']
wire = dict(task='scaffold_evidence_first', paths=paths)
system, user, meta = render_s3_prompt(fixed='fixed', schema={}, shared=[], wire=wire,
                                      decoder='', flags=[], round_fields=[])
assert unpack_s3_layout(user, meta)[1] == wire
print(json.dumps([paths, system, user]))
"""
    left, right = (json.loads(run_with_hash_seed(script, seed)) for seed in (0, 20261211))
    assert left[1] == right[1]
    assert (left[0] == right[0]) == (left[2] == right[2])
    for paths in (left[0], right[0]):
        assert len(paths) == 1
        paths[0]["repeated_loss_formulas"].sort()
    assert left[0] == right[0]
