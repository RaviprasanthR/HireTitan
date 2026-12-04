"""T001 smoke test: the package is installed and importable."""


def test_package_imports() -> None:
    import climb

    assert climb.__version__
