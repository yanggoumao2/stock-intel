import pytest

from stock_intel.symbols import parse


@pytest.mark.parametrize("raw,expected", [
    ("600519", "600519.SH"), ("sh600519", "600519.SH"), ("600519.SS", "600519.SH"),
    ("688981", "688981.SH"), ("000001", "000001.SZ"), ("300750.sz", "300750.SZ"),
    ("430047", "430047.BJ"), ("920001", "920001.BJ"),
    ("700", "00700.HK"), ("0700.HK", "00700.HK"), ("hk09988", "09988.HK"),
    ("aapl", "AAPL.US"), ("AAPL.US", "AAPL.US"), ("105.AAPL", "AAPL.US"),
    ("BRK.B", "BRK.B.US"), ("brk-b", "BRK.B.US"),
])
def test_parse(raw, expected):
    assert str(parse(raw)) == expected


@pytest.mark.parametrize("raw", ["", "  ", "12345678", "999999"])
def test_reject(raw):
    with pytest.raises(ValueError):
        parse(raw)
