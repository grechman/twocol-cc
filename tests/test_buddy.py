"""Unit tests for twocol.buddy — deterministic companion generation."""

from __future__ import annotations

import pytest

from twocol.buddy import (
    EYES,
    HATS,
    RARITY_FLOOR,
    SPECIES,
    STAT_NAMES,
    CompanionBones,
    _fnv1a,
    _mulberry32,
    generate_name,
    render_compact,
    render_sprite,
    roll_companion,
)


# ---------------------------------------------------------------------------
# 1. _fnv1a — deterministic hash
# ---------------------------------------------------------------------------


class TestFnv1a:
    def test_same_input_same_output(self):
        """Same string always produces the same hash."""
        assert _fnv1a("hello") == _fnv1a("hello")

    def test_different_inputs_differ(self):
        assert _fnv1a("hello") != _fnv1a("world")

    def test_returns_int(self):
        assert isinstance(_fnv1a("test"), int)

    def test_empty_string(self):
        """Empty string is valid and deterministic."""
        assert _fnv1a("") == _fnv1a("")


# ---------------------------------------------------------------------------
# 2. _mulberry32 — PRNG in [0, 1), deterministic from seed
# ---------------------------------------------------------------------------


class TestMulberry32:
    def test_deterministic_sequence(self):
        """Same seed produces identical sequences."""
        rng_a = _mulberry32(42)
        rng_b = _mulberry32(42)
        for _ in range(20):
            assert rng_a() == rng_b()

    def test_values_in_unit_interval(self):
        """Every value must satisfy 0 <= v < 1."""
        rng = _mulberry32(12345)
        for _ in range(1000):
            v = rng()
            assert 0.0 <= v < 1.0

    def test_different_seeds_differ(self):
        """Different seeds produce different first values."""
        a = _mulberry32(1)()
        b = _mulberry32(2)()
        assert a != b


# ---------------------------------------------------------------------------
# 3 & 4. roll_companion — determinism and variation
# ---------------------------------------------------------------------------


class TestRollCompanion:
    def test_same_user_same_companion(self):
        """Identical user_id always yields identical bones."""
        a = roll_companion("alice")
        b = roll_companion("alice")
        assert a.species == b.species
        assert a.rarity == b.rarity
        assert a.eye == b.eye
        assert a.hat == b.hat
        assert a.shiny == b.shiny
        assert a.stats == b.stats

    def test_different_users_differ(self):
        """Different user_ids produce at least one differing field."""
        a = roll_companion("user_one")
        b = roll_companion("user_two")
        differs = (
            a.species != b.species
            or a.rarity != b.rarity
            or a.eye != b.eye
            or a.hat != b.hat
            or a.shiny != b.shiny
            or a.stats != b.stats
        )
        assert differs, "Two different user_ids produced identical companions"

    def test_returns_companion_bones(self):
        bones = roll_companion("test")
        assert isinstance(bones, CompanionBones)

    def test_species_valid(self):
        bones = roll_companion("check_species")
        assert bones.species in SPECIES

    def test_eye_valid(self):
        bones = roll_companion("check_eye")
        assert bones.eye in EYES

    def test_hat_valid(self):
        bones = roll_companion("check_hat")
        assert bones.hat in HATS

    def test_all_stat_names_present(self):
        bones = roll_companion("stat_names")
        assert set(bones.stats.keys()) == set(STAT_NAMES)


# ---------------------------------------------------------------------------
# 5. Stats within expected ranges per rarity floor
# ---------------------------------------------------------------------------


class TestStatRanges:
    @pytest.mark.parametrize("uid", [f"range_test_{i}" for i in range(50)])
    def test_stats_within_bounds(self, uid: str):
        """Every stat should be between 1 and 100 inclusive."""
        bones = roll_companion(uid)
        for name, val in bones.stats.items():
            assert 1 <= val <= 100, f"{name}={val} out of [1,100] for uid={uid}"

    @pytest.mark.parametrize("uid", [f"floor_test_{i}" for i in range(50)])
    def test_non_dump_stats_above_floor(self, uid: str):
        """Non-dump stats should be at least the rarity floor."""
        bones = roll_companion(uid)
        floor = RARITY_FLOOR[bones.rarity]
        # At least 4 of 5 stats should be >= floor (1 dump stat allowed below)
        above = sum(1 for v in bones.stats.values() if v >= floor)
        assert above >= 4, (
            f"Too many stats below floor {floor} for rarity={bones.rarity}: "
            f"{bones.stats}"
        )


# ---------------------------------------------------------------------------
# 6. Shiny rate — ~1% over 10 000 rolls
# ---------------------------------------------------------------------------


class TestShinyRate:
    def test_shiny_rate_approximately_one_percent(self):
        """Roll 10000 companions; shiny count should be near 1%."""
        shiny_count = sum(
            roll_companion(f"shiny_test_{i}").shiny for i in range(10_000)
        )
        # 1% = 100; generous tolerance for PRNG variance
        assert 30 <= shiny_count <= 250, (
            f"Shiny count {shiny_count}/10000 outside [30, 250]"
        )


# ---------------------------------------------------------------------------
# 7. render_sprite — multi-line, contains eye character
# ---------------------------------------------------------------------------


class TestRenderSprite:
    def test_returns_multiline_string(self):
        bones = roll_companion("sprite_test")
        sprite = render_sprite(bones)
        assert isinstance(sprite, str)
        assert "\n" in sprite, "Sprite should be multi-line"

    def test_contains_eye_character(self):
        bones = roll_companion("sprite_eye")
        sprite = render_sprite(bones)
        assert bones.eye in sprite, (
            f"Eye '{bones.eye}' not found in sprite:\n{sprite}"
        )


# ---------------------------------------------------------------------------
# 8. render_compact — single line, contains eye character
# ---------------------------------------------------------------------------


class TestRenderCompact:
    def test_returns_single_line(self):
        bones = roll_companion("compact_test")
        face = render_compact(bones)
        assert isinstance(face, str)
        assert "\n" not in face, "Compact face should be a single line"

    def test_contains_eye_character(self):
        bones = roll_companion("compact_eye")
        face = render_compact(bones)
        assert bones.eye in face, (
            f"Eye '{bones.eye}' not found in compact face: {face}"
        )


# ---------------------------------------------------------------------------
# 9. generate_name — returns non-empty string
# ---------------------------------------------------------------------------


class TestGenerateName:
    def test_returns_non_empty_string(self):
        bones = roll_companion("name_test")
        name = generate_name(bones)
        assert isinstance(name, str)
        assert len(name) > 0

    def test_deterministic(self):
        bones = roll_companion("name_det")
        assert generate_name(bones) == generate_name(bones)


# ---------------------------------------------------------------------------
# 10. Hat assignment — common rarity always gets 'none'
# ---------------------------------------------------------------------------


class TestHatAssignment:
    def test_common_always_gets_no_hat(self):
        """Every common-rarity companion must have hat='none'."""
        common_count = 0
        for i in range(500):
            bones = roll_companion(f"hat_common_{i}")
            if bones.rarity == "common":
                common_count += 1
                assert bones.hat == "none", (
                    f"Common companion got hat='{bones.hat}' (uid=hat_common_{i})"
                )
        # Sanity: we should have found at least some commons
        assert common_count > 0, "No common companions found in 500 rolls"
