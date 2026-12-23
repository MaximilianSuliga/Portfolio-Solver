from pathlib import Path
from shutil import copytree

import pytest

from portfolio_solver.capital.__main__ import main
from portfolio_solver.capital.loader import load_capital_config
from portfolio_solver.capital.preview_adapter import read_preview_registry

EXAMPLES = Path(__file__).resolve().parents[2] / "examples" / "capital"
DEMO = EXAMPLES / "demo"


@pytest.fixture
def copied(tmp_path: Path) -> Path:
    destination = tmp_path / "example with spaces"
    copytree(DEMO, destination)
    return destination


def test_demo(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([str(DEMO)]) == 0
    out = capsys.readouterr().out
    assert "23.076923%" in out
    assert "53.846154%" in out
    assert "76.923077%" in out
    assert "joint feasibility not tested" in out


@pytest.mark.parametrize(
    ("folder", "option", "name", "code", "text"),
    [
        ("portfolios", "--portfolio", "no_cash", 0, "No new investment available."),
        ("portfolios", "--portfolio", "double_capital", 0, "10.000000%"),
        ("portfolios", "--portfolio", "cash_30pct_final", 0, "30.000000%"),
        ("portfolios", "--portfolio", "with_deposit", 0, "8.000000%"),
        ("constraints", "--constraints", "cap_conflict", 2, "CONFLICT: Info_Tech"),
        ("constraints", "--constraints", "cascade_permissions", 2, "asset caps=True"),
        ("constraints", "--constraints", "unrestricted", 0, "100.000000%"),
        ("constraints", "--constraints", "overlap", 0, "North_America"),
        ("filters", "--filter", "exclude_tech", 1, "filtered protected holding"),
        ("filters", "--filter", "passive", 0, "Protected total"),
    ],
)
def test_overrides_are_read_only(
    copied: Path,
    capsys: pytest.CaptureFixture[str],
    folder: str,
    option: str,
    name: str,
    code: int,
    text: str,
) -> None:
    before = {file.name: file.read_bytes() for file in copied.iterdir()}
    assert main([str(copied), option, str(EXAMPLES / folder / f"{name}.yaml")]) == code
    result = capsys.readouterr()
    assert text in result.out + result.err
    assert before == {file.name: file.read_bytes() for file in copied.iterdir()}


def test_duplicate_holding(copied: Path) -> None:
    path = copied / "portfolio.yaml"
    path.write_text(
        "portfolio:\n  current_holdings: {A: 5, A: 1}\n  new_cash_to_current_value_ratio: 0",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="duplicate key 'A'"):
        load_capital_config(copied)


def test_conflicting_ticker_lists_all_asset_names(
    copied: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = copied / "asset_groups.yaml"
    with path.open("a", encoding="utf-8") as file:
        file.write(
            '\n"02_2018":\n'
            '  start: "2018-01-01"\n'
            "  assets:\n"
            "    - name: Conflicting_A\n"
            "      ticker: FTG5.SG\n"
            "      groups: {USA: 1, North_America: 1, Crypto: 0, Low_Vola: 0}\n"
            "      tags: {management: passive, Asset_type: Equity, sector: Tech}\n"
            "    - name: Conflicting_B\n"
            "      ticker: FTG5.SG\n"
            "      groups: {USA: 1, North_America: 1, Crypto: 0, Low_Vola: 0}\n"
            "      tags: {management: passive, Asset_type: Equity, sector: Tech}\n"
            "    - name: Conflicting_C\n"
            "      ticker: FTG5.SG\n"
            "      groups: {USA: 1, North_America: 1, Crypto: 0, Low_Vola: 0}\n"
            "      tags: {management: passive, Asset_type: Equity, sector: Tech}\n"
        )

    assert main([str(copied)]) == 1
    assert (
        "conflicting names for ticker FTG5.SG: Conflicting_A, Conflicting_B, Conflicting_C"
        in capsys.readouterr().err
    )


@pytest.mark.parametrize(
    ("contents", "expected"),
    [
        ("constraints: {category_bounds: {USAA: {maximum: 0.50}}}", "unknown category"),
        ("constraints: {asset_maximums: {QDVE.DE: 0.50}}", "unknown asset maximum"),
        ("constraints: {asset_minimums: {MSCI_USA: 0.2}}", "asset_minimums"),
        ("constraint: {}", "expected exactly one top-level section"),
        ("constraints: [}", "constraints.yaml"),
    ],
)
def test_invalid_limits(
    copied: Path, contents: str, expected: str, capsys: pytest.CaptureFixture[str]
) -> None:
    (copied / "constraints.yaml").write_text(contents, encoding="utf-8")
    assert main([str(copied)]) == 1
    assert expected in capsys.readouterr().err


def test_deposit_bypasses_metadata_filter() -> None:
    registry = read_preview_registry(DEMO, filter_path=EXAMPLES / "filters" / "exclude_tech.yaml")
    assert "Overnight_Deposit" in registry.eligible
    assert "Info_Tech" not in registry.eligible
    assert "Info_Tech" in registry.configured


def test_disabled_deposit_cannot_be_held(copied: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (copied / "overnight_deposit.yaml").write_text(
        "overnight_deposit: {use_as_investable_asset: false}", encoding="utf-8"
    )
    assert (
        main([str(copied), "--portfolio", str(EXAMPLES / "portfolios" / "with_deposit.yaml")]) == 1
    )
    assert "unknown holding: Overnight_Deposit" in capsys.readouterr().err


def test_missing_field_even_in_unused_branch(copied: Path) -> None:
    (copied / "asset_filter.yaml").write_text(
        "asset_filter:\n  enabled: true\n  expression:\n    op: or\n    rules:\n"
        "      - {field: groups.USA, op: '==', value: 1}\n"
        "      - {field: tags.missing, op: '==', value: X}\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="missing filter field"):
        read_preview_registry(copied)


def test_missing_filter_not_silently_disabled(copied: Path) -> None:
    (copied / "asset_filter.yaml").unlink()
    with pytest.raises(ValueError, match="asset_filter.yaml"):
        read_preview_registry(copied)


def test_protected_floor_conflict_preserves_original_cap(copied: Path) -> None:
    path = EXAMPLES / "constraints" / "cascade_permissions.yaml"
    assert main([str(copied), "--constraints", str(path)]) == 2
    assert load_capital_config(copied, constraints=path).constraints.maximum_for("Info_Tech") == 0.5


@pytest.mark.parametrize(
    ("op", "threshold", "passes"),
    [
        ("==", 1, True),
        ("!=", 1, False),
        (">", 1, False),
        (">=", 1, True),
        ("<", 1, False),
        ("<=", 1, True),
    ],
)
def test_numeric_filter(copied: Path, op: str, threshold: int, passes: bool) -> None:
    (copied / "asset_filter.yaml").write_text(
        "asset_filter:\n  enabled: true\n"
        f"  expression: {{field: groups.USA, op: '{op}', value: {threshold}}}\n",
        encoding="utf-8",
    )
    registry = read_preview_registry(copied)
    assert ("Info_Tech" in registry.eligible) is passes


@pytest.mark.parametrize(
    "body",
    [
        "op: '=>', field: groups.USA, value: 0.7",
        "op: '==', field: groups.USA, value: '1'",
        "op: '>=', field: tags.sector, value: Tech",
        "op: 'or', rules: []",
    ],
)
def test_invalid_filter(copied: Path, body: str) -> None:
    (copied / "asset_filter.yaml").write_text(
        f"asset_filter:\n  enabled: true\n  expression: {{{body}}}\n", encoding="utf-8"
    )
    assert main([str(copied)]) == 1
