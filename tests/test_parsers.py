"""Unit tests for Lua response parsers.

Each parser takes list[str] (pipe-delimited lines from Lua print()) and returns
typed dataclasses. These tests verify the parsing logic with realistic fixtures.
"""

import pytest

from civ_mcp.lua.overview import parse_gameover_response, parse_overview_response
from civ_mcp.lua.units import (
    parse_combat_estimate,
    parse_threat_scan_response,
    parse_units_response,
)
from civ_mcp.lua.cities import parse_cities_response
from civ_mcp.lua.map import parse_map_response
from civ_mcp.lua.notifications import parse_end_turn_blocking


# ---------------------------------------------------------------------------
# parse_gameover_response
# ---------------------------------------------------------------------------


class TestParseGameover:
    def test_game_active(self):
        assert parse_gameover_response(["GAME_ACTIVE"]) is None

    def test_victory(self):
        lines = ["GAME_OVER|VICTORY|Gandhi|SCIENCE|alive|Gandhi"]
        result = parse_gameover_response(lines)
        assert result is not None
        assert result.is_game_over is True
        assert result.is_defeat is False
        assert result.winner_name == "Gandhi"
        assert result.victory_type == "SCIENCE"
        assert result.player_alive is True
        assert result.winner_leader == "Gandhi"

    def test_defeat(self):
        lines = ["GAME_OVER|DEFEAT|Gilgamesh|DOMINATION|dead|Gilgamesh"]
        result = parse_gameover_response(lines)
        assert result is not None
        assert result.is_defeat is True
        assert result.victory_type == "DOMINATION"
        assert result.player_alive is False

    def test_empty_lines(self):
        assert parse_gameover_response([]) is None

    def test_minimal_fields(self):
        """Only 2 fields — optional fields should get defaults."""
        lines = ["GAME_OVER|VICTORY"]
        result = parse_gameover_response(lines)
        assert result is not None
        assert result.winner_name == "Unknown"
        assert result.victory_type == "Unknown"


# ---------------------------------------------------------------------------
# parse_overview_response
# ---------------------------------------------------------------------------


class TestParseOverview:
    # Minimal 19-field main line: turn|pid|civ|leader|gold|gpt|sci|cul|faith|
    #   research|civic|cities|units|score|favor|fpt|pop|gold_income|maintenance
    MAIN_LINE = (
        "42|0|CIVILIZATION_INDIA|Gandhi|500.0|10.5|25.0|18.0|12.0|"
        "TECH_POTTERY|CIVIC_CODE_OF_LAWS|3|5|120|10|2|15|35.0|24.5"
    )

    def test_basic_fields(self):
        result = parse_overview_response([self.MAIN_LINE])
        assert result.turn == 42
        assert result.player_id == 0
        assert result.civ_name == "CIVILIZATION_INDIA"
        assert result.leader_name == "Gandhi"
        assert result.gold == 500.0
        assert result.gold_per_turn == 10.5
        assert result.science_yield == 25.0
        assert result.culture_yield == 18.0
        assert result.faith == 12.0
        assert result.current_research == "TECH_POTTERY"
        assert result.current_civic == "CIVIC_CODE_OF_LAWS"
        assert result.num_cities == 3
        assert result.num_units == 5
        assert result.score == 120

    def test_rankings(self):
        lines = [
            self.MAIN_LINE,
            "RANK|0|India|120",
            "RANK|1|Sumeria|95",
        ]
        result = parse_overview_response(lines)
        assert result.rankings is not None
        assert len(result.rankings) == 2
        assert result.rankings[0].civ_name == "India"
        assert result.rankings[1].score == 95

    def test_era_info(self):
        lines = [self.MAIN_LINE, "ERA|Classical|15|12|24"]
        result = parse_overview_response(lines)
        assert result.era_name == "Classical"
        assert result.era_score == 15
        assert result.era_dark_threshold == 12
        assert result.era_golden_threshold == 24

    def test_exploration(self):
        lines = [self.MAIN_LINE, "EXPLORE|200|1000"]
        result = parse_overview_response(lines)
        assert result.explored_land == 200
        assert result.total_land == 1000

    def test_empty_raises(self):
        with pytest.raises(ValueError, match="Empty overview response"):
            parse_overview_response([])

    def test_too_few_fields_raises(self):
        with pytest.raises(ValueError, match="expected >=14"):
            parse_overview_response(["1|2|3"])


# ---------------------------------------------------------------------------
# parse_units_response
# ---------------------------------------------------------------------------


class TestParseUnits:
    # Fields: uid|index|name|type|x,y|moves/max|hp/max|cs|rs|charges|targets|promo|upgrade|upgrade_target|upgrade_cost|valid_imps|religion
    WARRIOR = "0|0|Warrior|UNIT_WARRIOR|10,24|2.0/2.0|100/100|20|0|0||0|0|||"
    BUILDER = "1|1|Builder|UNIT_BUILDER|12,22|2.0/2.0|100/100|0|0|3||0|0|||IMPROVEMENT_FARM;IMPROVEMENT_MINE|"

    def test_basic_warrior(self):
        units = parse_units_response([self.WARRIOR])
        assert len(units) == 1
        u = units[0]
        assert u.unit_id == 0
        assert u.name == "Warrior"
        assert u.unit_type == "UNIT_WARRIOR"
        assert u.x == 10
        assert u.y == 24
        assert u.moves_remaining == 2.0
        assert u.health == 100
        assert u.combat_strength == 20
        assert u.ranged_strength == 0
        assert u.build_charges == 0

    def test_builder_with_improvements(self):
        units = parse_units_response([self.BUILDER])
        u = units[0]
        assert u.build_charges == 3
        assert "IMPROVEMENT_FARM" in u.valid_improvements
        assert "IMPROVEMENT_MINE" in u.valid_improvements

    def test_multiple_units(self):
        units = parse_units_response([self.WARRIOR, self.BUILDER])
        assert len(units) == 2

    def test_short_line_skipped(self):
        units = parse_units_response(["too|few|fields"])
        assert len(units) == 0

    def test_targets(self):
        line = "2|2|Archer|UNIT_ARCHER|5,5|2.0/2.0|100/100|25|25|0|14,6;15,7|0|0|||"
        units = parse_units_response([line])
        assert units[0].targets == ["14,6", "15,7"]


# ---------------------------------------------------------------------------
# parse_combat_estimate
# ---------------------------------------------------------------------------


class TestParseCombat:
    def test_melee_combat(self):
        # ESTIMATE|att_type|def_type|eff_att_cs|eff_def_cs|is_ranged|modifiers|my_hp|enemy_hp
        line = "ESTIMATE|UNIT_WARRIOR|UNIT_WARRIOR|20|20|0|Flanking +2;Fortified -4|100|100"
        result = parse_combat_estimate([line], att_cs=20, def_cs=20)
        assert result is not None
        assert result.attacker_type == "UNIT_WARRIOR"
        assert result.defender_type == "UNIT_WARRIOR"
        assert result.attacker_cs == 20
        assert result.defender_cs == 20
        assert result.is_ranged is False
        assert "Flanking +2" in result.modifiers
        assert "Fortified -4" in result.modifiers
        # Equal CS: damage should be base (24) for both sides
        assert result.est_damage_to_defender == 24
        assert result.est_damage_to_attacker == 24

    def test_ranged_no_counter(self):
        line = "ESTIMATE|UNIT_ARCHER|UNIT_WARRIOR|25|20|1||100|100"
        result = parse_combat_estimate([line], att_cs=25, def_cs=20)
        assert result is not None
        assert result.is_ranged is True
        assert result.est_damage_to_attacker == 0  # ranged = no counter
        assert result.est_damage_to_defender > 24  # attacker stronger

    def test_no_estimate_line(self):
        assert parse_combat_estimate(["some other line"], att_cs=20, def_cs=20) is None


# ---------------------------------------------------------------------------
# parse_threat_scan_response
# ---------------------------------------------------------------------------


class TestParseThreatScan:
    def test_standard_threat(self):
        line = "THREAT|63|Barbarian|UNIT_WARRIOR|15,30|100/100|CS:20|RS:0|dist:3|cs:0|uid:42"
        threats = parse_threat_scan_response([line])
        assert len(threats) == 1
        t = threats[0]
        assert t.owner_id == 63
        assert t.owner_name == "Barbarian"
        assert t.unit_type == "UNIT_WARRIOR"
        assert t.x == 15
        assert t.y == 30
        assert t.hp == 100
        assert t.combat_strength == 20
        assert t.distance == 3
        assert t.unit_id == 42

    def test_city_state_threat(self):
        line = (
            "THREAT|10|Zanzibar|UNIT_ARCHER|8,12|80/100|CS:25|RS:25|dist:2|cs:1|uid:5"
        )
        threats = parse_threat_scan_response([line])
        assert threats[0].is_city_state is True

    def test_non_threat_lines_skipped(self):
        threats = parse_threat_scan_response(["SOME_OTHER_LINE", "ALSO_NOT_THREAT"])
        assert len(threats) == 0

    def test_legacy_format(self):
        """Older format without owner_id/owner_name."""
        line = "THREAT|UNIT_WARRIOR|15,30|100/100|CS:20|RS:0|dist:3"
        threats = parse_threat_scan_response([line])
        assert len(threats) == 1
        assert threats[0].unit_type == "UNIT_WARRIOR"
        assert threats[0].x == 15


# ---------------------------------------------------------------------------
# parse_cities_response
# ---------------------------------------------------------------------------


class TestParseCities:
    # 30 pipe-separated fields: id|name|x,y|pop|food|prod|gold|sci|cul|faith|
    #   housing|amenities|turns_grow|building|prod_turns|defense|gar_hp|wall_hp|
    #   attack_targets|pillaged_districts|districts|loyalty|loyalty_max|loyalty_pt|
    #   turns_flip|food_surplus|food_stored|growth_threshold|pillaged_buildings|garrison
    CITY_LINE = (
        "0|Delhi|10,24|4|8.0|5.0|3.0|2.0|1.5|0.0|"
        "6.0|3|12|BUILDING_GRANARY|5|"
        "15|200/200|0/0|"
        "||DISTRICT_CITY_CENTER;DISTRICT_CAMPUS|"
        "100.0|100.0|5.0|0|3.5|20.0|36||Warrior"
    )

    def test_basic_city(self):
        cities, distances = parse_cities_response([self.CITY_LINE])
        assert len(cities) == 1
        c = cities[0]
        assert c.city_id == 0
        assert c.name == "Delhi"
        assert c.x == 10
        assert c.y == 24
        assert c.population == 4
        assert c.food == 8.0
        assert c.production == 5.0
        assert c.currently_building == "BUILDING_GRANARY"
        assert c.production_turns_left == 5

    def test_districts_parsed(self):
        cities, _ = parse_cities_response([self.CITY_LINE])
        assert "DISTRICT_CITY_CENTER" in cities[0].districts
        assert "DISTRICT_CAMPUS" in cities[0].districts

    def test_distances(self):
        lines = [self.CITY_LINE, "DIST|Delhi|Agra|8"]
        cities, distances = parse_cities_response(lines)
        assert len(cities) == 1
        assert len(distances) == 1
        assert "8 tiles" in distances[0]

    def test_short_line_skipped(self):
        cities, _ = parse_cities_response(["too|short"])
        assert len(cities) == 0


# ---------------------------------------------------------------------------
# parse_map_response
# ---------------------------------------------------------------------------


class TestParseMap:
    # Fields: x,y|terrain|feature|resource|hills|river|coastal|improvement|owner|units|
    #   visibility|fresh_water|yields|district|owner_name|own_units|route|move_cost
    PLAINS_TILE = "10,24|TERRAIN_PLAINS|none|none|0|1|0|none|-1|none|visible|1|2,1,0,0,0,0|none||||-1|1"
    HILLS_WITH_MINE = (
        "12,22|TERRAIN_PLAINS|none|RESOURCE_IRON:RESOURCECLASS_STRATEGIC|1|0|0|"
        "IMPROVEMENT_MINE|0|none|visible|0|1,3,0,0,0,0|none|India|none|-1|2"
    )

    def test_basic_tile(self):
        tiles = parse_map_response([self.PLAINS_TILE])
        assert len(tiles) == 1
        t = tiles[0]
        assert t.x == 10
        assert t.y == 24
        assert t.terrain == "TERRAIN_PLAINS"
        assert t.feature is None
        assert t.resource is None
        assert t.is_hills is False
        assert t.is_river is True
        assert t.owner_id == -1
        assert t.visibility == "visible"
        assert t.is_fresh_water is True

    def test_resource_with_class(self):
        tiles = parse_map_response([self.HILLS_WITH_MINE])
        t = tiles[0]
        assert t.resource == "RESOURCE_IRON"
        assert t.resource_class == "strategic"
        assert t.is_hills is True
        assert t.improvement == "IMPROVEMENT_MINE"
        assert t.owner_name == "India"
        assert t.movement_cost == 2

    def test_pillaged_improvement(self):
        line = "5,5|TERRAIN_GRASSLAND|none|none|0|0|0|IMPROVEMENT_FARM:PILLAGED|0|none|visible|0|0,0,0,0,0,0|none||||-1|1"
        tiles = parse_map_response([line])
        assert tiles[0].improvement == "IMPROVEMENT_FARM"
        assert tiles[0].is_pillaged is True

    def test_yields_parsing(self):
        tiles = parse_map_response([self.PLAINS_TILE])
        assert tiles[0].yields == (2, 1, 0, 0, 0, 0)

    def test_short_line_skipped(self):
        tiles = parse_map_response(["too|few|fields"])
        assert len(tiles) == 0


# ---------------------------------------------------------------------------
# parse_end_turn_blocking
# ---------------------------------------------------------------------------


class TestParseEndTurnBlocking:
    def test_none(self):
        assert parse_end_turn_blocking(["NONE"]) == []

    def test_single_blocker(self):
        blockers = parse_end_turn_blocking(
            ["BLOCKING|UNIT_NEEDS_ORDERS|Warrior at 10,24"]
        )
        assert len(blockers) == 1
        assert blockers[0] == ("UNIT_NEEDS_ORDERS", "Warrior at 10,24")

    def test_multiple_blockers(self):
        lines = [
            "BLOCKING|UNIT_NEEDS_ORDERS|Warrior at 10,24",
            "BLOCKING|CHOOSE_PRODUCTION|Delhi needs production",
        ]
        blockers = parse_end_turn_blocking(lines)
        assert len(blockers) == 2

    def test_empty_lines(self):
        assert parse_end_turn_blocking([]) == []


# ---------------------------------------------------------------------------
# parse_governors_response & narrate_governors (Secret Societies)
# ---------------------------------------------------------------------------


class TestGovernorsSecretSocieties:
    def test_query_uses_native_can_ever_appoint_filter(self):
        from civ_mcp.lua.governance import build_governors_query

        lua = build_governors_query()
        assert "CanEverAppointGovernor" in lua
        assert "GameInfo.SecretSocieties" in lua
        assert "GetSecretSociety" in lua

    def test_parse_and_narrate_discovered_secret_society(self):
        from civ_mcp.lua.governance import parse_governors_response
        from civ_mcp.narrate import narrate_governors

        status = parse_governors_response(
            [
                "STATUS|1|0|1|",
                "AVAILABLE|GOVERNOR_THE_EDUCATOR|平伽拉|教育家|科技文化总督|0",
                "AVAILABLE|GOVERNOR_OWLS_OF_MINERVA|弥涅耳瓦夜鹰|秘密结社|经济外交结社|1",
                "GOV_PROMO|GOVERNOR_OWLS_OF_MINERVA|GOVERNOR_PROMOTION_OWLS_OF_MINERVA_1|入会仪式|获得1个经济政策槽位|0|0",
            ]
        )
        assert status.points_available == 1
        assert status.joined_secret_society is None
        assert len(status.available_to_appoint) == 2
        assert status.available_to_appoint[0].is_secret_society is False
        assert status.available_to_appoint[1].is_secret_society is True
        text = narrate_governors(status)
        assert "Discovered Secret Societies available to join: 弥涅耳瓦夜鹰 (GOVERNOR_OWLS_OF_MINERVA)" in text
        assert "optional" in text
        assert "[SECRET SOCIETY" in text

    def test_parse_and_narrate_joined_secret_society_and_legacy_lines(self):
        from civ_mcp.lua.governance import parse_governors_response
        from civ_mcp.narrate import narrate_governors

        joined = parse_governors_response(
            [
                "STATUS|2|1|1|弥涅耳瓦夜鹰",
                "APPOINTED|GOVERNOR_OWLS_OF_MINERVA|弥涅耳瓦夜鹰|秘密结社|-1|Unassigned|1|0|1",
            ]
        )
        assert joined.joined_secret_society == "弥涅耳瓦夜鹰"
        assert joined.appointed[0].is_secret_society is True
        text = narrate_governors(joined)
        assert "Secret Society: 弥涅耳瓦夜鹰 (joined" in text
        assert "empire-wide, no city assignment needed" in text

        # Legacy format without trailing secret-society columns remains compatible
        legacy = parse_governors_response(
            [
                "STATUS|1|0|1",
                "AVAILABLE|GOVERNOR_THE_EDUCATOR|Pingala|Educator|Science",
            ]
        )
        assert legacy.joined_secret_society is None
        assert legacy.available_to_appoint[0].is_secret_society is False


# ---------------------------------------------------------------------------
# Fog-of-war & information boundary regression tests
# ---------------------------------------------------------------------------


class TestFogOfWarInformationBoundaries:
    def test_victory_world_rankings_1to1_and_no_demographics(self):
        from civ_mcp.lua.victory import (
            build_victory_progress_query,
            build_victory_proximity_query,
            parse_victory_progress_response,
        )
        from civ_mcp.narrate import narrate_victory_progress

        vp_lua = build_victory_progress_query()
        # Civ-5 style DEMOGRAPHICS and rival fogged spaceports must be removed
        assert "emitDemo(" not in vp_lua
        assert "DEMO|" not in vp_lua
        assert "PROJECT_LAUNCH_MARS_BASE" in vp_lua
        assert "GetNumProjectsAdvanced" in vp_lua
        assert "GetTouristsTo" in vp_lua
        # Unmet players appear anonymously in World Rankings while HUD Ribbon stats stay gated
        assert "Unmet Player #" in vp_lua
        assert "if met then" in vp_lua

        prox_lua = build_victory_proximity_query()
        assert "CULTURE_THREAT|" in prox_lua
        assert "DOM_THREAT|" in prox_lua
        assert "Unmet Player #" in prox_lua

        # Parse 1 met local player + 1 unmet anonymous rival
        vp = parse_victory_progress_response(
            [
                "VENABLED|VICTORY_TECHNOLOGY",
                "VENABLED|VICTORY_CULTURE",
                "VENABLED|VICTORY_CONQUEST",
                "PLAYER|0|英国|16|0|50|0|4|34|2|1|0|3|false|1|4.5|1.8|5.0|1|1|5|0|1|65|0|0|0",
                "PLAYER|1|Unmet Player #1|42|0|50|0|12|0|5|0|0|10|false|0|0.0|0.0|0.0|0|0|2|0|1|0|0|0|0",
                "CAPITAL|英国|true",
                "CAPITAL|Unmet Player #1|true",
            ]
        )
        text = narrate_victory_progress(vp)
        assert "DEMOGRAPHICS" not in text
        assert "#1 Unmet Player #1: 42" in text
        assert "#2 英国: 16" in text
        assert "HUD RIBBON (no rival civilizations met yet)" in text
        assert "Our progress: 5/11 foreign tourists" in text

    def test_resource_visibility_uses_native_is_resource_visible(self):
        from civ_mcp.lua._helpers import _LUA_RES_VISIBLE
        from civ_mcp.lua.map import (
            build_district_advisor_query,
            build_purchasable_tiles_query,
            build_stockpile_query,
            build_strategic_map_query,
            build_wonder_advisor_query,
        )

        assert "IsResourceVisible(resEntry.Hash)" in _LUA_RES_VISIBLE
        assert "PrereqCivic" in _LUA_RES_VISIBLE
        for lua in (
            build_district_advisor_query(65536, "DISTRICT_HARBOR"),
            build_wonder_advisor_query(65536, "BUILDING_PYRAMIDS"),
            build_purchasable_tiles_query(65536),
            build_strategic_map_query(),
        ):
            assert "IsResourceVisible" in lua
            assert "resVisible(" in lua
        assert "IsResourceVisible(row.Hash)" in build_stockpile_query()

    def test_city_states_great_people_trade_religion_and_map_mask_unmet_info(self):
        from civ_mcp.lua.cities import build_cities_query
        from civ_mcp.lua.congress import build_world_congress_query
        from civ_mcp.lua.diplomacy import build_deal_options_query
        from civ_mcp.lua.economy import build_trade_destinations_query
        from civ_mcp.lua.governance import build_city_states_query
        from civ_mcp.lua.great_people import build_great_people_query
        from civ_mcp.lua.map import build_found_city, build_map_area_query
        from civ_mcp.lua.notifications import build_notifications_query
        from civ_mcp.lua.overview import build_overview_query
        from civ_mcp.lua.religion import (
            build_pantheon_status_query,
            build_religion_status_query,
        )
        from civ_mcp.lua.units import (
            build_combat_estimate_query,
            build_threat_scan_query,
            build_unit_position_query,
            build_units_query,
        )

        cs_lua = build_city_states_query()
        assert "if suzID == me or pDiplo:HasMet(suzID)" in cs_lua
        assert '"Unmet Civilization"' in cs_lua

        gp_lua = build_great_people_query()
        assert "pDiplo:HasMet(entry.Claimant)" in gp_lua
        assert '"Unmet Civilization"' in gp_lua

        trade_lua = build_trade_destinations_query(1)
        assert "pDiplo:HasMet(i)" in trade_lua
        assert "pVis:IsRevealed(cx, cy)" in trade_lua

        rel_lua = build_religion_status_query()
        assert "pid == me or pDiplo:HasMet(pid)" in rel_lua
        assert "pVis:IsRevealed(cx, cy)" in rel_lua

        map_lua = build_map_area_query(10, 10, 2)
        assert "pDiplo:HasMet(owner)" in map_lua
        assert '"Unmet Civilization"' in map_lua
        assert "unitVisibleToMe(" in map_lua

        found_lua = build_found_city(1)
        assert "vis:IsRevealed(c:GetX(), c:GetY())" in found_lua
        assert '"an unseen city"' in found_lua

        # New Batch 1 leak closures
        cities_lua = build_cities_query()
        assert "d >= 1 and d <= 2" in cities_lua
        assert "isHostile and unitVisibleToMe(" in cities_lua

        assert "unitVisibleToMe(" in build_units_query()
        assert "unitVisibleToMe(" in build_threat_scan_query()
        assert "river -5" in build_combat_estimate_query(1, 5, 5)
        assert "pVis:IsRevealed(" in build_unit_position_query(1, 5, 5)
        assert "locRevealed" in build_notifications_query()
        assert "ERR:AT_WAR" in build_deal_options_query(1)
        assert "resVisible(row)" in build_deal_options_query(1)
        wc_lua = build_world_congress_query()
        assert "pid == me or pDiplo:HasMet(pid)" in wc_lua
        assert "sid == me or pDiplo:HasMet(sid)" in wc_lua
        assert "faith >= minFaith" in build_pantheon_status_query()
        assert 'print("EXPLORE|" .. revLand .. "|0")' in build_overview_query()


class TestBatch1And2UIAlignment:
    def test_tech_civics_unlocks_and_turns_formula(self):
        from civ_mcp.lua.tech import build_tech_civics_query, parse_tech_civics_response
        from civ_mcp.narrate import narrate_tech_civics

        lua = build_tech_civics_query()
        assert "myTraits" in lua
        assert "civicUnlocks" in lua
        assert "Improvement_BonusYieldChanges" in lua
        assert "math.max(0, cost - currentProg)" in lua
        assert "COMPLETED_TECHS|" in lua

        tc = parse_tech_civics_response(
            [
                "CURRENT|Mining|3|Code of Laws|2",
                "COMPLETED|1|0",
                "COMPLETED_TECHS|Pottery",
                "TECH|Mining|TECH_MINING|25|40|3|BOOSTED|Build a quarry|Mine; Harvest/Remove Woods||ERA_ANCIENT|40",
                "CIVIC|Code of Laws|CIVIC_CODE_OF_LAWS|20|50|2|UNBOOSTED|||ERA_ANCIENT|Policy[MILITARY]: Discipline (+5 vs Barbs); Policy[ECONOMIC]: Urban Planning (+1 Prod)|40",
                "LOCKED_CIVIC|Craftsmanship|CIVIC_CRAFTSMANSHIP|Code of Laws|ERA_ANCIENT|UNBOOSTED|Improve 3 tiles|40|Policy[MILITARY]: Agoge (+50% melee/ranged)",
            ]
        )
        assert tc.completed_techs == ["Pottery"]
        assert "Discipline" in tc.available_civics[0].unlocks
        text = narrate_tech_civics(tc)
        assert "Completed techs (1): Pottery" in text
        assert "Policy[MILITARY]: Discipline" in text
        assert "[cost 40]" in text
        # Boosted tech should not re-print trigger hint
        assert "Build a quarry" not in text

    def test_policies_and_governments_alignment(self):
        from civ_mcp.lua.governance import (
            build_available_governments_query,
            build_policies_query,
            parse_available_governments_response,
            parse_policies_response,
        )
        from civ_mcp.narrate import narrate_governments, narrate_policies

        assert "GetCostToUnlockPolicies" in build_policies_query()
        assert "GetAnarchyTurns" in build_available_governments_query()

        pol = parse_policies_response(
            [
                "GOV|GOVERNMENT_CHIEFDOM|Chiefdom|2|+0|Legacy none|0|50|0|0|1",
                "SLOT|0|SLOT_MILITARY|POLICY_DISCIPLINE|Discipline|+5 CS vs Barbarians",
                "AVAIL|POLICY_DISCIPLINE|Discipline|+5 CS vs Barbarians|SLOT_MILITARY|1",
                "AVAIL|POLICY_SURVEY|Survey|Double XP for recon|SLOT_MILITARY|0",
            ]
        )
        ptxt = narrate_policies(pol)
        assert "+5 CS vs Barbarians" in ptxt
        assert "unlocking costs 50 gold" in ptxt
        assert "[SLOTTED]" in ptxt

        govs = parse_available_governments_response(
            [
                "GOV|GOVERNMENT_CHIEFDOM|0|CURRENT|Chiefdom|SLOT_MILITARY,SLOT_ECONOMIC|None||GOVERNMENT_TIER_0|0",
                "GOV|GOVERNMENT_OLIGARCHY|1|AVAILABLE|Oligarchy|SLOT_MILITARY,SLOT_ECONOMIC,SLOT_DIPLOMATIC,SLOT_WILDCARD|+4 Melee CS|+20% XP|GOVERNMENT_TIER_1|2",
            ]
        )
        gtxt = narrate_governments(govs)
        assert "ANARCHY WARNING: 2 turns" in gtxt
        assert "+4 Melee CS" in gtxt

    def test_district_advisor_allows_water_and_map_shows_fog_yields(self):
        from civ_mcp.lua.map import (
            build_district_advisor_query,
            build_map_area_query,
            parse_district_advisor_response,
            parse_map_response,
        )
        from civ_mcp.narrate import narrate_map

        da_lua = build_district_advisor_query(65536, "DISTRICT_ROYAL_NAVY_DOCKYARD")
        assert "if plot and not plot:IsWater()" not in da_lua
        assert "GetAdjacencyYield" in da_lua
        assert "CityOperationResults.PLOTS" in da_lua

        placements = parse_district_advisor_response(
            ["DPLOT|10,12|0|0|4|0|0|4|Coast|1"]
        )
        assert placements[0].adjacency == {"gold": 4, "food": 1}

        map_lua = build_map_area_query(10, 10, 1)
        assert map_lua.index("plot:IsFreshWater()") < map_lua.index("if visible then")
        tiles = parse_map_response(
            [
                "10,10|TERRAIN_PLAINS|none|none|0|1|0|none|0|none|revealed|1|2,2,0,0,0,0|none|England|none|-1|1|3|Atlantis|BUILDING_STONEHENGE:1|0|0:0:0"
            ]
        )
        assert tiles[0].yields == (2, 2, 0, 0, 0, 0)
        assert tiles[0].appeal == 3
        assert tiles[0].continent == "Atlantis"
        assert tiles[0].wonder == "BUILDING_STONEHENGE"
        mtxt = narrate_map(tiles)
        assert "App:+3" in mtxt
        assert "Cont:Atlantis" in mtxt
        assert "[Wonder:STONEHENGE]" in mtxt

    def test_batch2_cities_faith_units_governors_gp_cs_religion(self):
        from civ_mcp.lua.cities import (
            build_cities_query,
            build_city_production_query,
            parse_cities_response,
            parse_city_production_response,
        )
        from civ_mcp.lua.governance import (
            parse_city_states_response,
            parse_dedications_response,
            parse_governors_response,
        )
        from civ_mcp.lua.great_people import parse_great_people_response
        from civ_mcp.lua.religion import (
            build_religion_beliefs_query,
            parse_religion_beliefs_response,
            parse_religion_status_response,
        )
        from civ_mcp.lua.units import build_builder_tasks_query, build_units_query
        from civ_mcp.narrate import (
            narrate_cities,
            narrate_city_production,
            narrate_city_states,
            narrate_dedications,
            narrate_governors,
            narrate_great_people,
            narrate_religion_founding_status,
            narrate_religion_status,
        )

        # Amenities no longer double-counted
        c_lua = build_cities_query()
        assert "amNeed + g:GetAmenities()" not in c_lua
        assert "YIELD_FAITH" in build_city_production_query(65536)

        cities, _ = parse_cities_response(
            [
                "65536|London|56,28|3|6.0|5.0|5.0|4.5|1.8|2.0|6.0|2|5|UNIT_SETTLER|4|15|200/200|0/0|||DISTRICT_CAMPUS@55,28:BUILDING|100.0|100.0|20.0|0|2.0|4.0|22||UNIT_WARRIOR|1|1/1|1|0|0:1|Pingala|+FOOD",
                "CITYTILES|65536|HORSES@55,30|",
            ]
        )
        ctext = narrate_cities(cities)
        assert "Faith 2.0" in ctext
        assert "Amenities 2/1 (+1)" in ctext
        assert "Districts 1/1" in ctext
        assert "[CAPITAL]" in ctext
        assert "HORSES@55,30" in ctext

        opts = parse_city_production_response(
            [
                "UNIT|UNIT_MISSIONARY|0|-1|-1|FAITH_ONLY|100|0|0|0|Mv:4",
                "UNIT|UNIT_WARRIOR|40|4|160|0|80|25|1|0|CS:20 Mv:2",
            ]
        )
        ptext = narrate_city_production(opts)
        assert "UNIT_MISSIONARY [FAITH ONLY] (faith: 100f)" in ptext
        assert "buy: 160g / 80f" in ptext
        assert "[25% done]" in ptext
        assert "[can train Corps]" in ptext

        # Unique improvements & coastal water builder tasks
        assert "not imp.TraitType" not in build_units_query()
        assert "IMPROVEMENT_OFFSHORE_OIL_RIG" in build_builder_tasks_query()

        # Governors owned promos + prereqs
        gov = parse_governors_response(
            [
                "STATUS|2|1|1|",
                "APPOINTED|GOVERNOR_THE_EDUCATOR|Pingala|Educator|65536|London|1|0|0",
                "GOV_OWNED_PROMO|GOVERNOR_THE_EDUCATOR|GOVERNOR_PROMOTION_EDUCATOR_LIBRARIAN|Librarian|+15% Sci/Cul|0|1||",
                "GOV_PROMO|GOVERNOR_THE_EDUCATOR|GOVERNOR_PROMOTION_EDUCATOR_CONNOISSEUR|Connoisseur|+1 Cul/pop|1|0|Librarian|",
            ]
        )
        gtext = narrate_governors(gov)
        assert "Owned promotions: Librarian" in gtext
        assert "[requires: Librarian]" in gtext

        # Great people points/turn + rivals
        gps = parse_great_people_response(
            [
                "GP|Great Scientist|Hypatia|Classical|60|Unclaimed|12|Library +1 Sci|gold:400,faith:300,recruit:false,reject:30|1|3.5|Unmet #1:18(+4.0/t)"
            ]
        )
        gptext = narrate_great_people(gps)
        assert "12/60 (+3.5/t)" in gptext
        assert "Unmet #1:18(+4.0/t)" in gptext
        assert "Pass cost: 30 GP pts" in gptext

        # City states quest + suzerain bonus
        cs = parse_city_states_response(
            [
                "TOKENS|1|45.0|3.0|100",
                "CS|10|Geneva|Scientific|2|1|Rome|1|Trigger Eureka for Archery|+15% Science at peace|4|Rome:4|0|0",
            ]
        )
        cstext = narrate_city_states(cs)
        assert "Influence: 45/100 (+3.0/t)" in cstext
        assert "Quest: Trigger Eureka for Archery" in cstext
        assert "Suzerain bonus: +15% Science at peace" in cstext

        # Dedications countdown
        ded = parse_dedications_response(["STATUS|Normal|0|10|12|24|0|7"])
        assert "Next era in: 7 turns" in narrate_dedications(ded)

        # Religion beliefs + city-state spread
        assert "GetReligions()" in build_religion_beliefs_query()
        rf = parse_religion_beliefs_response(
            [
                "STATUS|relCreated=-1|pantheon=1|faith=100",
                "FOUNDED_REL|Catholicism|Rome|Work Ethic (+Prod); Tithe (+Gold)",
            ]
        )
        assert "Catholicism (Rome): Work Ethic" in narrate_religion_founding_status(rf)
        rs = parse_religion_status_response(
            ["RCITY|10|Geneva|Geneva|Catholicism|5|Catholicism:4|12,18|1|Catholicism:120"]
        )
        rstext = narrate_religion_status(rs)
        assert "Geneva [City-State]" in rstext
        assert "at (12,18)" in rstext
        assert "[pressure: Catholicism:120]" in rstext


class TestBatch3DeepUIAlignment:
    def test_diplomacy_visibility_grievances_timers_casus_belli_and_third_party(self):
        from civ_mcp.lua.diplomacy import (
            build_deal_options_query,
            build_diplomacy_query,
            build_pending_deals_query,
            parse_deal_options_response,
            parse_diplomacy_response,
        )
        from civ_mcp.narrate import narrate_deal_options, narrate_diplomacy

        d_lua = build_diplomacy_query()
        assert "GetAllianceTurnsUntilExpiration" in d_lua
        assert "THIRD_WAR|" in d_lua
        assert "THIRD_ALLY|" in d_lua
        assert "CASUS|" in d_lua
        assert 'war == "1" and nRevCities or nCivCities' in d_lua

        civs = parse_diplomacy_response(
            [
                "CIV|1|Rome|Trajan|1|0|UNFRIENDLY|-50|3|1|0|0|0|1|0",
                "TIMERS|1|Friendship:12t left",
                "CASUS|1|Surprise War,Formal War",
                "THIRD_WAR|1|2|Rome|Greece",
                "THIRD_ALLY|1|3|Rome|Egypt|Research",
            ]
        )
        dtext = narrate_diplomacy(civs)
        assert "visibility: Secret" in dtext
        assert "grievances: 50 against us" in dtext
        assert "we have Open Borders" in dtext
        assert "Timers: Friendship:12t left" in dtext
        assert "Casus Belli: Surprise War, Formal War" in dtext
        assert "At war with: Greece" in dtext
        assert "Allied with: Egypt (Research)" in dtext

        # Trade options Great Works & pending deals name resolution
        assert "GetGreatWorkInSlot" in build_deal_options_query(1)
        assert "GetValueTypeNameID" in build_pending_deals_query()
        opts = parse_deal_options_response(
            [
                "CIV|1|Rome",
                "GW|OURS|0|The Iliad|WRITING",
                "GW|THEIRS|5|Mona Lisa|PORTRAIT",
            ]
        )
        otxt = narrate_deal_options(opts)
        assert "The Iliad (WRITING)" in otxt
        assert "Mona Lisa (PORTRAIT)" in otxt

    def test_trade_spies_congress_and_monopolies_resources(self):
        from civ_mcp.lua.congress import (
            build_world_congress_query,
            parse_world_congress_response,
        )
        from civ_mcp.lua.economy import (
            build_trade_routes_query,
            parse_trade_routes_response,
        )
        from civ_mcp.lua.espionage import build_get_spies_query, parse_spies_response
        from civ_mcp.lua.map import (
            build_empire_resources_query,
            parse_empire_resources_response,
        )
        from civ_mcp.narrate import (
            narrate_empire_resources,
            narrate_spies,
            narrate_trade_routes,
            narrate_world_congress,
        )

        # Trade routes trading post + remaining turns
        assert "TurnsRemaining" in build_trade_routes_query()
        tr = parse_trade_routes_response(
            [
                "TRADE_STATUS|2|1|0",
                "ROUTE|10|London|Rome|Rome|0|0|0|1|0||0||G6|G2|50,20|14",
            ]
        )
        tr_text = narrate_trade_routes(tr)
        assert "Trading Post" in tr_text
        assert "[14t left]" in tr_text
        assert "at (50,20)" in tr_text

        # Spies: GS ops + turns remaining + promotions
        s_lua = build_get_spies_query()
        assert "SPY_LISTENING_POST" in s_lua
        assert "SPY_DISRUPT_ROCKETRY" in s_lua
        assert "GetSpyOperationEndTurn" in s_lua
        spies = parse_spies_response(
            ["1|Bond|10|12|2|30|0|Rome|1|SIPHON_FUNDS,LISTENING_POST|LISTENING_POST|on_mission|5|Linguist,Quartermaster"]
        )
        stext = narrate_spies(spies)
        assert "mission: LISTENING_POST (5t left)" in stext
        assert "promos: Linguist, Quartermaster" in stext

        # World Congress emergencies
        assert "GetEmergencyInfoTable" in build_world_congress_query()
        wc = parse_world_congress_response(
            [
                "WC_STATUS|false|12|80|5|0,10,30",
                "WC_EMERG|World's Fair||22|our score: 150",
            ]
        )
        wctext = narrate_world_congress(wc)
        assert "Active Emergencies / Competitions:" in wctext
        assert "World's Fair, 22t left — our score: 150" in wctext

        # Empire resources: Monopolies, imported vs home tradeable, pillaged, truly unowned nearby
        er_lua = build_empire_resources_query()
        assert "GetEconomicManager" in er_lua
        assert "tPlot:GetOwner() == -1" in er_lua
        assert "IsImprovementPillaged" in er_lua
        sp, owned, nearby, lux = parse_empire_resources_response(
            [
                "LUXURY_OWNED|WINE|3",
                "LUXURY_OWNED|SILK|1",
                "OWNED|WINE|luxury|1|10,10|0|PLANTATION|2/3 (66% MONOPOLY)",
                "OWNED|WINE|luxury|1|11,10|0|INDUSTRY|2/3 (66% MONOPOLY)",
                "OWNED|IRON|strategic|0|12,10|1|MINE|",
            ]
        )
        er_text = narrate_empire_resources(sp, owned, nearby, lux)
        assert "WINE: 3 (1 tradeable; 1 imported (not tradeable); global: 2/3 (66% MONOPOLY))" in er_text
        assert "SILK: 1 (1 imported (not tradeable))" in er_text
        assert "PILLAGED [MINE]" in er_text
        assert "improved [INDUSTRY]" in er_text
