import os
import time

from cs2.config_manager import detect, parse_convars

SAMPLE = '''"config"
{
	"convars"
	{
		"sensitivity"		"1.37"
		"zoom_sensitivity_ratio"		"0.818933"
		"cl_crosshairsize"		"2"
	}
}
'''


def test_parse_convars():
    c = parse_convars(SAMPLE)
    assert c["sensitivity"] == "1.37" and c["zoom_sensitivity_ratio"] == "0.818933"


def test_detect_prefers_newest_file(tmp_path):
    steam = tmp_path / "Steam"
    old = steam / "userdata" / "111" / "730" / "local" / "cfg" / "cs2_user_convars_0_slot0.vcfg"
    new = steam / "userdata" / "222" / "730" / "remote" / "cfg" / "cs2_user_convars_0_slot0.vcfg"
    for p, sens in ((old, "2.0"), (new, "1.37")):
        p.parent.mkdir(parents=True)
        p.write_text(SAMPLE.replace("1.37", sens))
    past = time.time() - 3600
    os.utime(old, (past, past))
    found = detect([steam])
    assert [f.account_id for f in found] == ["222", "111"]
    assert found[0].sensitivity == 1.37


def test_detect_handles_missing_sensitivity_and_missing_steam(tmp_path):
    p = tmp_path / "Steam" / "userdata" / "1" / "730" / "remote" / "cfg" / "cs2_user_convars_0_slot0.vcfg"
    p.parent.mkdir(parents=True)
    p.write_text('"config" { "convars" { "volume" "0.5" } }')
    assert detect([tmp_path / "Steam"])[0].sensitivity is None
    assert detect([tmp_path / "nowhere"]) == []
