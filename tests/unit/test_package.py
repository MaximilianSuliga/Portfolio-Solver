from importlib import import_module


def test_package_is_importable() -> None:
    package = import_module("portfolio_solver")
    assert package.__name__ == "portfolio_solver"
