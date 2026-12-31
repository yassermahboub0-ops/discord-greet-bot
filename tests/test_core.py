import asyncio
import io
import json
from datetime import datetime, timezone

import pytest
from PIL import Image

from conftest import png
from welcomebot.config.settings import default_settings, load_settings
from welcomebot.database import Repository
from welcomebot.imaging import ImageError, prepare_upload, render_banner
from welcomebot.ui.panels import parse_design
from welcomebot.utils import validation
from welcomebot.utils.placeholders import PlaceholderContext, placeholder, REGISTRY, render


def ctx(**kw):
    values = dict(user_id=664610867790217226, username="nou_redine", display_name="Nouredine👑",
                  server="Nova", member_count=142, member_number=142,
                  created_at=datetime(2019, 1, 5, tzinfo=timezone.utc),
                  joined_at=datetime(2026, 12, 2, 14, 48, tzinfo=timezone.utc))
    values.update(kw)
    return PlaceholderContext(**values)


def test_placeholders():
    c = ctx()
    assert render("{user}", c) == "<@664610867790217226>"
    assert render("{username}", c) == r"nou\_redine"
    assert render("{server} {member_count} {user_id}", c) == "Nova 142 664610867790217226"
    assert render("{join_date} {join_time}", c) == "02/12/2026 14:48"
    assert render("{account_age}", c) == "7 years"
    assert render("{unknown} {{ } {", c) == "{unknown} {{ } {"
    # values are not expanded a second time
    assert render("{display_name}", ctx(display_name="{user_id}", markdown=False)) == "{user_id}"
    assert render("{join_time}", ctx(tz="Asia/Tokyo")) == "23:48"
    assert render("{join_time}", ctx(tz="Not/AZone")) == "14:48"


def test_placeholders_are_extensible():
    placeholder("shout", "test")(lambda c: c.server.upper())
    try:
        assert render("{shout}", ctx()) == "NOVA"
    finally:
        REGISTRY.pop("shout")


@pytest.mark.parametrize("name", ["Nouredine👑", "نور الدين", "𝓝𝓸𝓾𝓻", "👑👑", "x" * 200, "", "山田太郎", "a\u202eb\x00"])
def test_banner_handles_odd_names(name):
    out = render_banner(default_settings()["welcome"]["banner"],
                        ctx(display_name=name, server=name, markdown=False), avatar=None)
    assert Image.open(io.BytesIO(out)).size == (1344, 756)


@pytest.mark.parametrize("size", [(400, 200), (1920, 1080), (600, 900)])
def test_banner_dimensions_and_assets(size):
    design = default_settings()["welcome"]["banner"]
    design["width"], design["height"] = size
    for layer in design["layers"].values():
        layer["enabled"] = True
    out = render_banner(design, ctx(markdown=False), avatar=png(), logo=png((0, 0, 200)),
                        background=png((10, 90, 10), (300, 300)))
    assert Image.open(io.BytesIO(out)).size == (size[0], min(size[1], 1080))


def test_banner_survives_garbage_design_and_bytes():
    design = load_settings({"welcome": {"banner": {
        "width": 10**9, "background_color": "nope",
        "layers": {"heading": {"font": "missing", "color": "x", "size": -5, "align": "??"},
                   "avatar": {"shape": "star", "size": 99999}}}}})["welcome"]["banner"]
    assert render_banner(design, ctx(markdown=False), avatar=b"junk", background=b"junk")


def test_upload_validation():
    assert prepare_upload(png(size=(3000, 1000)), 1920).startswith(b"\x89PNG")
    for bad in (b"not an image", b"0" * (9 * 1024 * 1024), png(size=(5000, 5000))):
        with pytest.raises(ImageError):
            prepare_upload(bad, 1920)


def test_validation():
    assert validation.color("f2a65a") == "#F2A65A"
    assert validation.links("Rules | https://a.example/x")[0]["label"] == "Rules"
    for bad in (lambda: validation.color("red"), lambda: validation.links("x | javascript:alert(1)"),
                lambda: validation.links("no separator"), lambda: validation.timezone_name("../etc"),
                lambda: validation.pair("1", 0, 100, "p"), lambda: validation.number("nan", 0, 1, "n")):
        with pytest.raises(ValueError):
            bad()


def test_load_settings_rejects_bad_types():
    s = load_settings({"welcome": {"enabled": "yes", "channel_id": "12", "elements": []},
                       "dm": {"links": [1, {"label": "a"}]}, "extra": 1})
    assert s["welcome"]["enabled"] is False and s["welcome"]["channel_id"] is None
    assert s["welcome"]["elements"]["title"] is True and s["dm"]["links"] == [] and "extra" not in s
    assert load_settings("junk") == default_settings()


def test_design_import():
    design = default_settings()["welcome"]["banner"]
    design["layers"]["heading"]["x"] = 500
    assert parse_design(json.dumps(design).encode(), "welcome")["layers"]["heading"]["x"] == 100
    for bad in (b"{", b"[]", b"{}", b"x" * 40_000):
        with pytest.raises(ValueError):
            parse_design(bad, "welcome")


def test_persistence_isolation_and_concurrency(tmp_path):
    async def go():
        repo = Repository(tmp_path / "a.db")
        await repo.connect()
        await repo.update_settings(1, lambda s: s["welcome"].update(title="One", channel_id=11))
        await repo.update_settings(2, lambda s: s["welcome"].update(title="Two"))
        await repo.set_asset(1, "welcome_logo", b"abc")
        await asyncio.gather(*[repo.update_settings(
            3, lambda s: s["dm"].__setitem__("content", s["dm"]["content"] + "!")) for _ in range(20)])
        with pytest.raises(ValueError):
            await repo.update_settings(1, lambda s: (_ for _ in ()).throw(ValueError()))
        await repo.close()

        repo = Repository(tmp_path / "a.db")           # restart
        await repo.connect()
        assert (await repo.get_settings(1))["welcome"]["title"] == "One"
        assert (await repo.get_settings(1))["welcome"]["channel_id"] == 11
        assert (await repo.get_settings(2))["welcome"]["title"] == "Two"
        assert (await repo.get_settings(3))["dm"]["content"].endswith("!" * 20)
        assert await repo.get_asset(1, "welcome_logo") == b"abc"
        assert await repo.get_asset(2, "welcome_logo") is None
        await repo.db.execute("UPDATE welcome_guild_settings SET data='{broken' WHERE guild_id=2")
        assert (await repo.get_settings(2)) == default_settings()
        await repo.close()
    asyncio.run(go())


def test_arabic_without_raqm(monkeypatch):
    from welcomebot.imaging import fonts
    monkeypatch.setattr(fonts.features, "check", lambda name: False)
    runs = fonts.shape("نور الدين", "Poppins", 30)
    assert len(runs) == 1 and runs[0][0]


def test_emoji_are_dropped():
    from welcomebot.imaging import fonts
    assert "".join(t for t, _ in fonts.shape("Nouredine👑", "Poppins Bold", 30)) == "Nouredine"
