import io
import zipfile
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


def zip_text(name: str, text: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(name, text)
    return buffer.getvalue()


@pytest.fixture
def old_bhavcopy_zip() -> bytes:
    return zip_text("cm05JUL2024bhav.csv", (FIXTURES / "bhavcopy_old_20240705.csv").read_text())


@pytest.fixture
def udiff_bhavcopy_zip() -> bytes:
    text = (FIXTURES / "bhavcopy_udiff_20240705.csv").read_text()
    return zip_text("BhavCopy_NSE_CM_0_0_0_20240705_F_0000.csv", text)
