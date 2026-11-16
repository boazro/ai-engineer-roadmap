import aie_core


def test_package_imports() -> None:
    assert aie_core.__version__ == "0.1.0"
