"""Only choices supplied by the application belong in enums."""

from enum import StrEnum


class SourceProvider(StrEnum):
    YAHOO = "yahoo"
    CSV = "csv"
    MEMORY = "memory"


class Frequency(StrEnum):
    MONTHLY = "monthly"
    WEEKLY = "weekly"
    DAILY = "daily"


class SelectionMethod(StrEnum):
    GLOBAL_TOP_N = "global_top_n"
    CLUSTER_ROUND_ROBIN = "cluster_round_robin"


class CorrelationInterpretation(StrEnum):
    POSITIVE = "positive"
    ABSOLUTE = "absolute"


class RankingMethod(StrEnum):
    PERCENTILE_COMPOSITE = "percentile_composite"


class AggregationMethod(StrEnum):
    ARITHMETIC = "weighted_arithmetic_mean"
    GEOMETRIC = "weighted_geometric_mean"


class MetricId(StrEnum):
    SHARPE = "sharpe_ratio"
    CALMAR = "calmar_ratio"
    STERLING = "sterling_ratio"


class Direction(StrEnum):
    HIGHER = "higher_is_better"
    LOWER = "lower_is_better"


class RateSource(StrEnum):
    FIXED = "fixed"
    EFFECTIVE_DATED = "effective_dated"


class FilterOp(StrEnum):
    EQ = "=="
    NE = "!="
    GT = ">"
    GE = ">="
    LT = "<"
    LE = "<="
    IN = "in"
    AND = "and"
    OR = "or"
    NOT = "not"


class Severity(StrEnum):
    WARNING = "warning"
    ERROR = "error"
