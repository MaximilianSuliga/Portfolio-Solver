import shutil
from datetime import date
from pathlib import Path

import pytest

from portfolio_solver.configuration_loader import ConfigurationLoader
from portfolio_solver.dto.__main__ import main
from portfolio_solver.dto.enums import CorrelationInterpretation, RateSource
from portfolio_solver.yaml_reader import ConfigurationError

TESTS = Path(__file__).resolve().parents[1]
EXAMPLES = TESTS.parent / "examples" / "asset_filters"


@pytest.fixture
def config(tmp_path: Path) -> Path:
    return shutil.copytree(TESTS / "fixtures" / "dto_filter", tmp_path / "config")


def change(config: Path, filename: str, old: str, new: str) -> None:
    path = config / filename
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def test_default_bundle(config: Path) -> None:
    result = ConfigurationLoader().load(config)
    first, second = result.groups
    assert first.intended_month == date(2016, 1, 1)
    assert first.start == date(2015, 12, 1)
    assert len(first.cumulative) == 2
    assert len(second.cumulative) == 4
    assert len(second.introduced) == 2
    assert result.config.selection.correlation_interpretation is CorrelationInterpretation.POSITIVE
    assert result.config.overnight_deposit.fixed_annual_fraction == pytest.approx(0.02)
    assert result.config.ecb_rates[date(2016, 3, 22)] == -0.4
    assert result.config.benchmarks[0].name == "70_30"
    assert result.exit_code == 0


@pytest.mark.parametrize(
    "profile,expected", [("or", 4), ("and", 0), ("low_vola", 0), ("no_swaps", 4), ("nested", 0)]
)
def test_profiles_are_isolated(config: Path, profile: str, expected: int) -> None:
    loader = ConfigurationLoader()
    result = loader.load(config, filter_path=EXAMPLES / f"{profile}.yaml")
    assert len(result.groups[-1].cumulative) == expected
    assert len(result.eligibility.eligible) == expected
    assert result.exit_code == (0 if expected else 2)
    assert len(loader.load(config).eligibility.eligible) == 4


def test_enable_default_expression(config: Path) -> None:
    change(config, "asset_filter.yaml", "enabled: false", "enabled: true")
    change(config, "asset_groups.yaml", "Asset_type: Equity", "Asset_type: Swaps")
    result = ConfigurationLoader().load(config)
    assert result.eligibility.excluded_names == ("Info_Tech",)
    assert len(result.groups[0].cumulative) == 1
    assert len(result.groups[1].introduced) == 2
    assert len(result.groups[1].cumulative) == 3
    assert result.exit_code == 2
    assert not result.config.benchmarks
    assert result.diagnostics[-1].code == "invalid_benchmark"


def test_keep_other_benchmarks(config: Path) -> None:
    change(config, "benchmarks.yaml", "benchmarks:", "benchmarks:\n  bad: {Tech: {weight: 1.0}}")
    result = ConfigurationLoader().load(config)
    assert len(result.config.benchmarks) == 1
    assert result.exit_code == 2
    assert "Tech" in result.diagnostics[0].message


def test_invalid_weight_total(config: Path) -> None:
    change(config, "benchmarks.yaml", "0.7", "0.3")
    assert main([str(config)]) == 2


@pytest.mark.parametrize(
    "file,old,new",
    [
        ("asset_filter.yaml", "enabled: false", "enabled: true\n  enabled: false"),
        ("asset_filter.yaml", "op: or", "op: exec"),
        ("selection.yaml", "positive", "postive"),
        ("selection.yaml", "select_top: 20", "select_top: 0"),
        ("asset_groups.yaml", "QDVE.DE", "XD9U.DE"),
        ("asset_groups.yaml", "Info_Tech", "MSCI_USA"),
        ("asset_groups.yaml", ", Low_Vola: 0", ""),
        ("asset_groups.yaml", "2015-12-01", "2030-01-01"),
        ("overnight_deposit.yaml", "ecb_rates:", "ecb_rates: {}\necb_rates:"),
        ("overnight_deposit.yaml", '"1999-01-10"', "1999-01-07"),
        ("overnight_deposit.yaml", "fixed_annual_rate: 2.00", "fixed_annual_rate: .nan"),
    ],
)
def test_fatal(config: Path, file: str, old: str, new: str) -> None:
    change(config, file, old, new)
    with pytest.raises(ConfigurationError, match=file):
        ConfigurationLoader().load(config)


def test_effective_dated(config: Path) -> None:
    change(config, "overnight_deposit.yaml", "rate_source: fixed", "rate_source: effective_dated")
    result = ConfigurationLoader().load(config)
    assert result.config.overnight_deposit.rate_source is RateSource.EFFECTIVE_DATED


def test_duplicate_ticker_warning(config: Path) -> None:
    data = (config / "asset_groups.yaml").read_text(encoding="utf-8")
    first = data[data.index("    - name: Info_Tech") : data.index("    - name: MSCI_USA")]
    change(
        config,
        "asset_groups.yaml",
        "    - name: MSCI_USA_Momentum",
        first + "    - name: MSCI_USA_Momentum",
    )
    result = ConfigurationLoader().load(config)
    assert len(result.groups[1].introduced) == 2
    assert len(result.groups[1].cumulative) == 4
    assert result.diagnostics[0].code == "duplicate_ticker"


def test_cli(config: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main([str(config)]) == 0
    assert "Eligible: 4" in capsys.readouterr().out
    args = [str(config), "--filter", str(EXAMPLES / "and.yaml")]
    assert main(args) == 2
    assert "empty_window" in capsys.readouterr().err
    assert main([*args, "--protected", "Info_Tech"]) == 1
    assert "protected" in capsys.readouterr().err


def test_missing_filter_does_not_silently_disable(config: Path) -> None:
    (config / "asset_filter.yaml").unlink()
    assert main([str(config)]) == 1
