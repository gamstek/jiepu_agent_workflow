"""Compile the reviewed rule registry into indexed S3 signal channels."""

from collections import Counter
from decimal import Decimal
import re


# v2 readers must honor conditional-only channels and their intensity gates.
CHANNEL_INDEX_VERSION = "2"
CHANNEL_INDEX_SCHEMA = """
CREATE TABLE scaffold_channels (
    channel_id TEXT PRIMARY KEY,
    rule_node_key TEXT NOT NULL REFERENCES nodes(key),
    ordinal INTEGER NOT NULL UNIQUE,
    source_kind TEXT NOT NULL,
    ion_formula TEXT,
    charge INTEGER,
    loss_formula TEXT,
    theoretical_da TEXT,
    mass_precision INTEGER,
    nominal_loss_da INTEGER,
    CHECK ((source_kind='ion' AND ion_formula IS NOT NULL AND charge IS NOT NULL
            AND loss_formula IS NULL AND theoretical_da IS NULL AND mass_precision IS NULL AND nominal_loss_da IS NULL)
           OR (source_kind='precursor' AND ion_formula IS NULL AND charge IS NULL
               AND loss_formula IS NOT NULL AND theoretical_da IS NOT NULL
               AND mass_precision IS NOT NULL AND nominal_loss_da IS NOT NULL))
);
CREATE INDEX scaffold_channels_ion ON scaffold_channels(ion_formula, charge) WHERE source_kind='ion';
CREATE INDEX scaffold_channels_loss ON scaffold_channels(theoretical_da, loss_formula) WHERE source_kind='precursor';
CREATE TABLE scaffold_channel_alternatives (
    source_nominal_mz INTEGER NOT NULL,
    loss_formula TEXT NOT NULL,
    ion_formula TEXT NOT NULL,
    charge INTEGER NOT NULL,
    channel_id TEXT NOT NULL REFERENCES scaffold_channels(channel_id),
    PRIMARY KEY (source_nominal_mz, loss_formula, ion_formula, charge, channel_id)
);
CREATE TABLE scaffold_channel_observations (
    channel_id TEXT NOT NULL REFERENCES scaffold_channels(channel_id),
    ordinal INTEGER NOT NULL,
    relation TEXT NOT NULL,
    observation_node_key TEXT NOT NULL REFERENCES nodes(key),
    PRIMARY KEY (channel_id, ordinal)
);
"""
_ELEMENT_COUNT = re.compile(r"([A-Z][a-z]?)(\d*)")
_ALTERNATIVE_CHANNEL = re.compile(r"(\d+)[−-]([A-Z][A-Za-z0-9]*)")


def _loss_formula(components):
    counts = Counter()
    for component in components:
        formula = component.removesuffix("·")
        parts = _ELEMENT_COUNT.findall(formula)
        if not parts or "".join(element + count for element, count in parts) != formula:
            raise ValueError(f"S3 规则的差量组成无法解析：{component}")
        for element, count in parts:
            counts[element] += int(count or 1)
    return "".join(element + (str(counts[element]) if counts[element] != 1 else "")
                   for element in sorted(counts, key=lambda element: (element != "C", element != "H", element)))


def _channel_rows(book):
    channels = []
    alternatives = set()
    observations = []
    if book["schema_version"] != 1:
        raise ValueError("S3 已核对规则登记的版本与通道编译器不兼容")
    for rule_key, rule in book["rules"].items():
        rule_node_key = f"curated-rule:{rule_key}"
        policy = rule.get("execution", {})
        floor = policy.get("minimum_relative_intensity_pct", 0)
        if (policy.get("peak") not in ("product", "base_product")
                or type(floor) not in (int, float) or not 0 <= floor <= 100
                or type(policy.get("conditional_only", False)) is not bool
                or (floor and not policy.get("conditional_only"))
                or not isinstance(policy.get("minimum_modifications"), dict)
                or not all(type(n) is int and n > 0 for n in policy["minimum_modifications"].values())
                or not policy.get("caution") or not rule["scope"].get("subtype")):
            raise ValueError(f"S3 规则的执行条件不完整：{rule_key}")
        ion = rule.get("diagnostic_ion")
        losses = rule.get("neutral_losses", ())
        if bool(ion) == bool(losses):
            raise ValueError(f"S3 已核对规则的主要通道类型不唯一：{rule_key}")

        if ion:
            channel_id = f"{rule_key}:ion"
            channels.append((channel_id, rule_node_key, len(channels), "ion", ion["ion_formula"], ion["charge"],
                             None, None, None, None))
        else:
            loss_channels = {}
            for loss in losses:
                nominal = int(loss["nominal_da"])
                channel_id = f"{rule_key}:loss:{nominal}"
                mass = Decimal(loss["theoretical_da"])
                channels.append((channel_id, rule_node_key, len(channels), "precursor", None, None,
                                 _loss_formula(loss["components"]), format(mass, "f"), -mass.as_tuple().exponent,
                                 nominal))
                loss_channels[nominal] = channel_id

        for ordinal, link in enumerate(rule["observation_links"]):
            observation_id = link["observation_id"]
            observation = book["observations"][observation_id]
            relation = link["relation"]
            if ion:
                linked = [channel_id]
                if relation == "alternative_channel":
                    alternative = _ALTERNATIVE_CHANNEL.fullmatch(observation["reported_channel"])
                    if not alternative:
                        raise ValueError(f"S3 规则的并列通道无法解析：{observation_id}")
                    source, loss_formula = alternative.groups()
                    alternatives.add((int(source), loss_formula, observation["ion_formula"], observation["charge"],
                                      channel_id))
            else:
                observed = {product["nominal_loss_da"] for product in observation.get("ms2_products", ())
                            if policy["peak"] == "product" or Decimal(product["relative_intensity_pct"]) == 100}
                linked = [identifier for nominal, identifier in loss_channels.items() if nominal in observed]
                if not linked:
                    raise ValueError(f"S3 差量观测没有可追溯的通道：{observation_id}")
            observations.extend((identifier, ordinal, relation, f"curated-observation:{observation_id}")
                                for identifier in linked)
    return channels, sorted(alternatives), sorted(observations)


def add_scaffold_channel_index(connection, book):
    channels, alternatives, observations = _channel_rows(book)
    connection.executemany("INSERT INTO scaffold_channels VALUES (?,?,?,?,?,?,?,?,?,?)", channels)
    connection.executemany("INSERT INTO scaffold_channel_alternatives VALUES (?,?,?,?,?)", alternatives)
    connection.executemany("INSERT INTO scaffold_channel_observations VALUES (?,?,?,?)", observations)
    connection.execute("INSERT INTO metadata VALUES ('scaffold_channel_index_version',?)", (CHANNEL_INDEX_VERSION,))


def verify_scaffold_channel_index(connection, book):
    actual = connection.execute("SELECT value FROM metadata WHERE key='scaffold_channel_index_version'").fetchone()
    if actual is None or actual[0] != CHANNEL_INDEX_VERSION:
        raise ValueError("S3 通道索引的版本不一致")
    expected_rows = _channel_rows(book)
    checks = (
        ("scaffold_channels", "ordinal"), ("scaffold_channel_alternatives", "1,2,3,4,5"),
        ("scaffold_channel_observations", "channel_id,ordinal"),
    )
    for (table, order_by), expected in zip(checks, expected_rows, strict=True):
        actual_rows = [tuple(row) for row in connection.execute(f"SELECT * FROM {table} ORDER BY {order_by}")]
        if actual_rows != expected:
            raise ValueError(f"S3 通道索引与已核对规则不一致：{table}")
    return dict(scaffold_channel_index_version=CHANNEL_INDEX_VERSION, scaffold_channels_checked=len(expected_rows[0]),
                scaffold_channel_alternatives_checked=len(expected_rows[1]),
                scaffold_channel_observations_checked=len(expected_rows[2]))
