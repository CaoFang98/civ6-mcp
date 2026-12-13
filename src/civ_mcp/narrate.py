"""Server-side narration — human-readable text formatting for LLM consumption.

All functions are pure: data in, string out. No side effects, no I/O.
"""

from __future__ import annotations

from civ_mcp import lua as lq


def narrate_overview(ov: lq.GameOverview) -> str:
    diff_str = f" | {ov.difficulty}" if ov.difficulty else ""
    speed_str = ""
    if ov.game_speed_name:
        if ov.speed_cost_multiplier != 100:
            speed_str = (
                f" | {ov.game_speed_name} speed ({ov.speed_cost_multiplier}% costs)"
            )
        else:
            speed_str = f" | {ov.game_speed_name} speed"
    lines = []
    lines.extend(
        [
            f"Turn {ov.turn}{f'/{ov.max_turns}' if ov.max_turns else ''} | {ov.civ_name} ({ov.leader_name}) | Score: {ov.score}{diff_str}{speed_str}",
            f"Gold: {ov.gold:.0f} ({ov.gold_per_turn:+.0f}/turn)"
            + (
                f" | Income: {ov.gold_income:.0f} | Maintenance: -{ov.total_maintenance:.0f} (units: {ov.unit_maintenance})"
                if ov.gold_income > 0 or ov.total_maintenance > 0
                else ""
            )
            + f" | Science: {ov.science_yield:.1f} | Culture: {ov.culture_yield:.1f} | Faith: {ov.faith:.0f} | Favor: {ov.diplomatic_favor} ({ov.favor_per_turn:+d}/turn)",
            f"Research: {ov.current_research} | Civic: {ov.current_civic}",
            f"Cities: {ov.num_cities} | Population: {ov.total_population} | Units: {ov.num_units}"
            + (
                " — "
                + ", ".join(
                    f"{count} {name}"
                    for name, count in sorted(
                        ov.unit_breakdown.items(), key=lambda x: x[1], reverse=True
                    )
                )
                if ov.unit_breakdown
                else ""
            ),
        ]
    )
    if ov.total_land > 0:
        pct = ov.explored_land * 100 // ov.total_land
        lines.append(
            f"Explored: {pct}% of land ({ov.explored_land}/{ov.total_land} tiles)"
        )
    elif ov.explored_land > 0:
        lines.append(f"Explored: {ov.explored_land} land tiles")
    if ov.religions_max > 0:
        if ov.our_religion:
            lines.append(
                f"Religion: {ov.our_religion} ({ov.religions_founded}/{ov.religions_max} slots)"
            )
        elif ov.religions_founded >= ov.religions_max:
            others = ", ".join(
                f"{r.civ_name}: {r.religion_name}" for r in (ov.founded_religions or [])
            )
            lines.append(
                f"Religion: NONE — all {ov.religions_max} slots filled ({others})"
            )
        else:
            remaining = ov.religions_max - ov.religions_founded
            lines.append(
                f"Religion: none yet ({remaining}/{ov.religions_max} slots remaining — Great Prophet needed)"
            )
    if ov.enabled_victories:
        vname_map = {
            "VICTORY_TECHNOLOGY": "Science",
            "VICTORY_CONQUEST": "Domination",
            "VICTORY_CULTURE": "Culture",
            "VICTORY_RELIGIOUS": "Religious",
            "VICTORY_DIPLOMATIC": "Diplomatic",
        }
        all_types = [
            "VICTORY_TECHNOLOGY",
            "VICTORY_CONQUEST",
            "VICTORY_CULTURE",
            "VICTORY_RELIGIOUS",
            "VICTORY_DIPLOMATIC",
        ]
        enabled = [vname_map[v] for v in all_types if v in ov.enabled_victories]
        disabled = [vname_map[v] for v in all_types if v not in ov.enabled_victories]
        lines.append(
            f"Victory: {', '.join(enabled)} only"
            + (f" (disabled: {', '.join(disabled)})" if disabled else "")
        )
    if ov.era_name:
        score_status = ""
        if ov.era_score >= ov.era_golden_threshold:
            score_status = " -> GOLDEN AGE"
        elif ov.era_score < ov.era_dark_threshold:
            deficit = ov.era_dark_threshold - ov.era_score
            score_status = f" !! {deficit} short of avoiding Dark Age"
        lines.append(
            f"Era: {ov.era_name} | Score: {ov.era_score} (Dark: {ov.era_dark_threshold}, Golden: {ov.era_golden_threshold}){score_status}"
        )
    if ov.rankings:
        all_scores = [(ov.civ_name, ov.score)] + [
            (r.civ_name, r.score) for r in ov.rankings
        ]
        all_scores.sort(key=lambda x: x[1], reverse=True)
        rank_strs = [f"{name} {score}" for name, score in all_scores]
        lines.append(f"Rankings: {' > '.join(rank_strs)}")
    return "\n".join(lines)


_RANK_NAMES = {1: "Recruit", 2: "Agent", 3: "Special Agent", 4: "Senior Agent"}


def narrate_spies(spies: list[lq.SpyInfo]) -> str:
    if not spies:
        return "No spies available yet."
    lines = [f"Spies ({len(spies)}):"]
    for s in spies:
        rank_name = _RANK_NAMES.get(s.rank, f"Rank {s.rank}")
        loc = f"({s.x},{s.y})"
        if s.city_name != "none":
            owner_tag = " [own]" if s.city_owner == 0 else ""
            loc = f"{s.city_name}{owner_tag} ({s.x},{s.y})"
        ops = ", ".join(s.available_ops) if s.available_ops else "none"
        mission_tag = (
            f" | mission: {s.current_mission}"
            + (f" ({s.turns_remaining}t left)" if s.turns_remaining > 0 else "")
            if s.current_mission != "none"
            else (f" | in transit ({s.turns_remaining}t left)" if s.turns_remaining > 0 else "")
        )
        promo_tag = f" | promos: {', '.join(s.promotions)}" if s.promotions else ""
        escape_tag = " ** [ESCAPING — needs escape route] **" if s.is_escaping else ""
        lines.append(
            f"  id:{s.unit_id} [{rank_name}] {s.name} — at {loc} | moves:{s.moves}"
            f" | xp:{s.xp}{promo_tag}{mission_tag} | ops: {ops}{escape_tag}"
        )
    lines.append("")
    lines.append("Actions:")
    lines.append(
        "  Travel: spy_action(unit_id, action='travel', target_x, target_y)"
        " — send spy to own city or city-state"
    )
    lines.append(
        "  Mission: spy_action(unit_id, action=MISSION_TYPE, target_x, target_y)"
        " — spy must already be in target city"
    )
    lines.append(
        "  Mission types: COUNTERSPY, GAIN_SOURCES, SIPHON_FUNDS, STEAL_TECH_BOOST,"
        " SABOTAGE_PRODUCTION, GREAT_WORK_HEIST, RECRUIT_PARTISANS,"
        " NEUTRALIZE_GOVERNOR, FABRICATE_SCANDAL"
    )
    return "\n".join(lines)


def narrate_units(
    units: list[lq.UnitInfo],
    threats: list[lq.ThreatInfo] | None = None,
    trade_status: lq.TradeRouteStatus | None = None,
) -> str:
    if not units:
        return "No units."
    # Build trader route lookup: unit_id -> TraderInfo
    trader_routes: dict[int, lq.TraderInfo] = {}
    if trade_status:
        for t in trade_status.traders:
            if t.on_route:
                trader_routes[t.unit_id] = t
    lines = [f"{len(units)} units:"]
    for u in units:
        strength = ""
        if u.combat_strength > 0 or u.ranged_strength > 0 or u.bombard_strength > 0:
            s_parts = []
            if u.combat_strength > 0:
                s_parts.append(f"CS:{u.combat_strength}")
            if u.ranged_strength > 0:
                s_parts.append(f"RS:{u.ranged_strength}")
            if u.bombard_strength > 0:
                s_parts.append(f"Bmb:{u.bombard_strength}")
            strength = " " + " ".join(s_parts)
        form_tag = f" [{u.formation}]" if u.formation else ""
        status = ""
        if u.health < u.max_health:
            status = f" [HP: {u.health}/{u.max_health}]"
        if u.is_embarked:
            status += " [EMBARKED]"
        if u.fortify_turns > 0:
            status += f" [FORTIFIED +{min(u.fortify_turns * 3, 6)}]"
        if u.moves_remaining < 0.01:
            status += " (no moves)"
        # Annotate traders on active routes
        route_flag = ""
        if u.unit_id in trader_routes:
            tr = trader_routes[u.unit_id]
            route_type = "Domestic" if tr.is_domestic else "International"
            route_flag = (
                f" [ON ROUTE: {tr.route_origin} -> {tr.route_dest} ({route_type})]"
            )
        charges = f" charges:{u.build_charges}" if u.build_charges > 0 else ""
        xp_str = f" xp:{u.xp}/{u.xp_needed}" if u.xp_needed > 0 else ""
        religion_flag = ""
        if u.religion:
            short = u.religion.replace("RELIGION_", "")
            religion_flag = f" [{short}]"
        promo_flag = " **NEEDS PROMOTION**" if u.needs_promotion else ""
        upgrade_flag = ""
        if u.can_upgrade:
            upgrade_flag = f" **CAN UPGRADE to {u.upgrade_target} ({u.upgrade_cost}g)**"
        elif u.upgrade_target:
            upgrade_flag = f" (upgrades to {u.upgrade_target})"
        moves_disp = (
            f"{int(u.moves_remaining)}/{int(u.max_moves)}"
            if u.moves_remaining == int(u.moves_remaining)
            else f"{u.moves_remaining:.1f}/{int(u.max_moves)}"
        )
        lines.append(
            f"  {u.name} ({u.unit_type}){form_tag} at ({u.x},{u.y}) —{strength} "
            f"moves {moves_disp}{charges}{xp_str}{religion_flag}{status}{route_flag}{promo_flag}{upgrade_flag} "
            f"[id:{u.unit_id}, idx:{u.unit_index}]"
        )
        if u.owned_promotions:
            lines.append(f"    Promotions: {', '.join(u.owned_promotions)}")
        if u.gp_ability:
            lines.append(f"    GP Ability: {u.gp_ability}")
        if u.targets:
            for t in u.targets:
                lines.append(f"    >> CAN ATTACK: {t}")
        if u.valid_improvements:
            lines.append(f"    >> Can build: {', '.join(u.valid_improvements)}")
    if threats:
        lines.append("")
        lines.append(f"Nearby threats ({len(threats)}):")
        # Group threats by owner
        from collections import defaultdict

        by_owner: dict[int, list[lq.ThreatInfo]] = defaultdict(list)
        for t in threats:
            by_owner[t.owner_id].append(t)
        # Sort: at-war/barbarian owners first, then by unit count
        for owner_id in sorted(
            by_owner.keys(),
            key=lambda oid: (0 if oid == 63 else 1, -len(by_owner[oid])),
        ):
            owner_threats = by_owner[owner_id]
            owner_name = owner_threats[0].owner_name
            if owner_id == 63:
                label = f"Barbarian ({len(owner_threats)} unit{'s' if len(owner_threats) != 1 else ''}):"
            else:
                cs_tag = " (city-state)" if owner_threats[0].is_city_state else ""
                label = f"{owner_name}{cs_tag} ({len(owner_threats)} unit{'s' if len(owner_threats) != 1 else ''}):"
            lines.append(f"  {label}")
            for t in sorted(owner_threats, key=lambda t: t.distance):
                rs_str = f" RS:{t.ranged_strength}" if t.ranged_strength > 0 else ""
                lines.append(
                    f"    {t.unit_type} at ({t.x},{t.y}) — CS:{t.combat_strength}{rs_str} "
                    f"HP:{t.hp}/{t.max_hp} ({t.distance} tiles away)"
                )
    return "\n".join(lines)


def narrate_builder_tasks(
    tasks: list[lq.BuilderTask], builders: list[lq.BuilderInfo]
) -> str:
    if not builders:
        return "No builders with charges available."
    idle = [b for b in builders if b.moves > 0]
    lines = [f"=== BUILDER TASKS ({len(tasks)} tasks, {len(idle)} idle builders) ==="]
    if not tasks:
        lines.append("")
        lines.append("No tiles need improvement in your territory.")
        lines.append("")
        _append_builder_list(lines, builders)
        return "\n".join(lines)

    # Group by priority
    by_priority: dict[str, list[lq.BuilderTask]] = {
        "urgent": [],
        "high": [],
        "normal": [],
    }
    for t in tasks:
        by_priority.setdefault(t.priority, []).append(t)

    for pri, label in [("urgent", "URGENT"), ("high", "HIGH"), ("normal", "NORMAL")]:
        group = by_priority.get(pri, [])
        if not group:
            continue
        lines.append("")
        lines.append(f"{label}:")
        # Sort by distance so nearest tasks come first
        for t in sorted(group, key=lambda t: t.distance):
            if t.resource_class == "pillaged":
                action = f"repair {t.resource}"
            else:
                imp_label = t.improvement.replace("IMPROVEMENT_", "")
                suffix = ""
                if t.resource_class == "luxury":
                    suffix = "+"
                elif t.resource_class == "strategic":
                    suffix = "*"
                res_prefix = f"{t.resource}{suffix} — " if t.resource else ""
                action = f"{res_prefix}build {imp_label}"

            builder_str = ""
            if t.nearest_builder_id >= 0:
                builder_str = f" — nearest builder id:{t.nearest_builder_id}, {t.distance} tile{'s' if t.distance != 1 else ''}"
            lines.append(
                f"  ({t.x},{t.y}): {action} [city: {t.city_name}]{builder_str}"
            )

    lines.append("")
    _append_builder_list(lines, builders)
    return "\n".join(lines)


def _append_builder_list(lines: list[str], builders: list[lq.BuilderInfo]) -> None:
    idle = [b for b in builders if b.moves > 0]
    busy = [b for b in builders if b.moves <= 0]
    lines.append(f"IDLE BUILDERS ({len(idle)}):")
    for b in idle:
        lines.append(
            f"  id:{b.unit_id} at ({b.x},{b.y}) — {b.charges} charges, {b.moves:.0f} moves"
        )
    if busy:
        lines.append(f"BUSY BUILDERS ({len(busy)}):")
        for b in busy:
            lines.append(
                f"  id:{b.unit_id} at ({b.x},{b.y}) — {b.charges} charges (no moves)"
            )


def narrate_cities(
    cities: list[lq.CityInfo], distances: list[str] | None = None
) -> str:
    if not cities:
        return "No cities."
    lines = [f"{len(cities)} cities:"]
    for c in cities:
        building = (
            c.currently_building
            if c.currently_building not in ("NONE", "nothing")
            else "nothing"
        )
        prod_str = f"Building: {building}"
        if building != "nothing" and c.production_turns_left > 0:
            prod_str += f" ({c.production_turns_left} turns)"
        defense = ""
        if c.wall_max_hp > 0:
            defense = (
                f" | Walls {c.wall_hp}/{c.wall_max_hp}"
                f" Garrison {c.garrison_hp}/{c.garrison_max_hp}"
                f" Def:{c.defense_strength}"
            )
        elif c.garrison_max_hp > 0:
            defense = (
                f" | HP:{c.garrison_hp}/{c.garrison_max_hp} Def:{c.defense_strength}"
            )
        elif c.defense_strength > 0:
            defense = f" | Def:{c.defense_strength}"
        garrison_str = (
            c.garrison_unit.replace("UNIT_", "") if c.garrison_unit else "none"
        )
        if defense:
            defense += f" Gar:{garrison_str}"
        else:
            defense = f" | Gar:{garrison_str}"
        loyalty_str = ""
        if c.loyalty_per_turn < 0 or c.loyalty < 75:
            flip_info = (
                f", flips in {c.turns_to_loyalty_flip} turns"
                if c.turns_to_loyalty_flip > 0
                else ""
            )
            loyalty_str = f" | !! Loyalty: {c.loyalty:.0f}/{c.loyalty_max:.0f} ({c.loyalty_per_turn:+.1f}/turn{flip_info})"
        # Growth display: show surplus and progress, not just turns
        if c.turns_to_grow <= 0 or c.food_surplus <= 0:
            growth_str = f"STAGNANT ({c.food_surplus:+.1f} food/t)"
        elif c.turns_to_grow <= 5:
            growth_str = f"{c.food_stored:.0f}/{c.growth_threshold} food ({c.turns_to_grow}t, {c.food_surplus:+.1f}/t)"
        else:
            growth_str = f"{c.food_stored:.0f}/{c.growth_threshold} food ({c.turns_to_grow}t, {c.food_surplus:+.1f}/t)"
        cap_tag = " [CAPITAL]" if c.is_capital else ""
        siege_tag = " !! UNDER SIEGE" if c.is_under_siege else ""
        am_net = c.amenities - c.amenities_needed
        am_str = (
            f"{c.amenities}/{c.amenities_needed} ({am_net:+d})"
            if c.amenities_needed > 0
            else f"{c.amenities} ({am_net:+d})"
        )
        extras = []
        if c.governor_name:
            extras.append(f"Gov:{c.governor_name}")
        if c.yield_focus:
            extras.append(f"Focus:{c.yield_focus}")
        if c.power_required > 0:
            extras.append(
                f"Power:{'OK' if c.is_powered else 'UNPOWERED'}({c.power_required})"
            )
        extra_str = (" | " + " ".join(extras)) if extras else ""
        lines.append(
            f"  {c.name}{cap_tag} (pop {c.population}) at ({c.x},{c.y}) — "
            f"Food {c.food:.1f} Prod {c.production:.1f} Gold {c.gold:.1f} "
            f"Sci {c.science:.1f} Cul {c.culture:.1f} Faith {c.faith:.1f} | "
            f"Housing {c.housing:.0f} Amenities {am_str} | "
            f"Districts {c.specialty_districts_built}/{c.specialty_districts_cap} | "
            f"Growth: {growth_str} | {prod_str}{defense}{siege_tag}{loyalty_str}{extra_str} "
            f"[id:{c.city_id}]"
        )
        # Growth warnings
        if c.food_surplus < 0:
            lines.append(
                f"    !! STARVING: {c.food_surplus:+.1f} food/t — city will lose population!"
            )
        elif c.food_surplus == 0 and c.turns_to_grow <= 0:
            lines.append(
                "    !! STAGNANT: 0 food surplus — needs farm, granary, or trade route"
            )
        elif c.turns_to_grow > 15:
            lines.append(
                f"    !! SLOW GROWTH: {c.turns_to_grow} turns to next pop — needs farm, granary, or trade route"
            )
        if c.currently_building == "CORRUPTED_QUEUE":
            lines.append(
                "    !! QUEUE EMPTY (stale entry cleared) — set new production with set_city_production"
            )
        for t in c.attack_targets:
            lines.append(f"    >> CAN ATTACK: {t}")
        if c.districts:
            dist_strs = []
            for d in c.districts:
                dtype, coords = d.split("@")
                short = dtype.replace("DISTRICT_", "")
                dist_strs.append(f"{short}({coords})")
            lines.append(f"    Districts: {' '.join(dist_strs)}")
        if c.buildings:
            lines.append(f"    Buildings: {', '.join(c.buildings)}")
        if c.pillaged_districts or c.pillaged_buildings:
            pill_names = [d.replace("DISTRICT_", "") for d in c.pillaged_districts]
            pill_bldgs = [b.replace("BUILDING_", "") for b in c.pillaged_buildings]
            all_pillaged = pill_names + pill_bldgs
            lines.append(
                f"    !! PILLAGED: {', '.join(all_pillaged)}"
                " (repair via set_city_production)"
            )
        if c.pillaged_improvements:
            lines.append(
                f"    !! PILLAGED TILES: {', '.join(c.pillaged_improvements)} (send builder to repair)"
            )
        if c.unimproved_resources:
            lines.append(f"    Needs builder: {', '.join(c.unimproved_resources)} (unimproved)")
    if distances:
        lines.append("")
        lines.append("City Distances:")
        for d in distances:
            lines.append(f"  {d}")
    return "\n".join(lines)


def narrate_pathing_estimate(est: lq.PathingEstimate) -> str:
    if est.turns == -2:
        return "Unit has no moves remaining this turn."
    if est.turns < 0:
        return (
            "Unreachable — no path found. Destination may be in fog, "
            "behind foreign borders, or blocked by impassable terrain."
        )
    if est.turns == 0:
        return f"Reachable this turn ({est.total_tiles} tiles in path, all within movement range)."
    wp_str = ""
    if est.waypoints and len(est.waypoints) > 2:
        wp_str = f"\n  Path: {est.waypoints[0]} -> ... -> {est.waypoints[-1]}"
    return (
        f"~{est.turns} turns ({est.total_tiles} tiles total, "
        f"{est.reachable_this_turn} reachable this turn){wp_str}"
    )


def narrate_combat_estimate(est: lq.CombatEstimate) -> str:
    atk_type = "Ranged" if est.is_ranged else "Melee"
    mods_str = ", ".join(est.modifiers) if est.modifiers else "none"
    lines = [
        f"Combat Estimate ({atk_type}):",
        f"  {est.attacker_type} (CS:{est.attacker_cs}, HP:{est.attacker_hp}) vs "
        f"{est.defender_type} (CS:{est.defender_cs}, HP:{est.defender_hp})",
        f"  Modifiers: {mods_str}",
        f"  Est damage to defender: ~{est.est_damage_to_defender}",
    ]
    if not est.is_ranged:
        lines.append(f"  Est damage to attacker: ~{est.est_damage_to_attacker}")
    if est.est_damage_to_defender >= est.defender_hp:
        lines.append("  -> LIKELY KILL")
    elif not est.is_ranged and est.est_damage_to_attacker >= est.attacker_hp:
        lines.append("  -> WARNING: attacker likely dies!")
    return "\n".join(lines)


def narrate_city_production(options: list[lq.ProductionOption]) -> str:
    if not options:
        return "No production options available."
    units = [o for o in options if o.category == "UNIT" and not o.is_repair]
    buildings = [o for o in options if o.category == "BUILDING" and not o.is_repair]
    districts = [o for o in options if o.category == "DISTRICT" and not o.is_repair]
    projects = [o for o in options if o.category == "PROJECT"]
    repairs = [o for o in options if o.is_repair]

    def _fmt(o: lq.ProductionOption) -> str:
        t = f", {o.turns} turns" if o.turns > 0 else ""
        buy_parts = []
        if o.gold_cost > 0:
            buy_parts.append(f"{o.gold_cost}g")
        if o.faith_cost > 0:
            buy_parts.append(f"{o.faith_cost}f")
        buy = f", buy: {' / '.join(buy_parts)}" if buy_parts else ""
        tag = " [REPAIR]" if o.is_repair else (" [FAITH ONLY]" if o.faith_only else "")
        prog = f" [{o.progress_pct}% done]" if o.progress_pct > 0 else ""
        form = ""
        if o.can_corps or o.can_army:
            f_list = []
            if o.can_corps:
                f_list.append("Corps")
            if o.can_army:
                f_list.append("Army")
            form = f" [can train {'/'.join(f_list)}]"
        detail = f" — {o.details}" if o.details else ""
        coords = ""
        if o.is_repair and o.repair_x is not None:
            coords = f" at ({o.repair_x},{o.repair_y})"
        if o.faith_only:
            return f"  {o.item_name}{tag} (faith: {o.faith_cost}f){detail}"
        return f"  {o.item_name}{tag}{coords} (cost {o.cost}{t}{buy}){prog}{form}{detail}"

    lines = []
    if units:
        lines.append("Units:")
        for o in units:
            lines.append(_fmt(o))
    if buildings:
        lines.append("Buildings:")
        for o in buildings:
            lines.append(_fmt(o))
    if districts:
        lines.append("Districts:")
        for o in districts:
            lines.append(_fmt(o))
    if projects:
        lines.append("Projects:")
        for o in projects:
            lines.append(_fmt(o))
    if repairs:
        lines.append("Repairs (pillaged — queue to fix):")
        for o in repairs:
            lines.append(_fmt(o))
    return "\n".join(lines)


def narrate_map(tiles: list[lq.TileInfo]) -> str:
    if not tiles:
        return "No tiles."
    lines = [f"{len(tiles)} tiles:"]
    for t in tiles:
        parts = [t.terrain.replace("TERRAIN_", "")]
        if t.is_hills:
            parts.append("Hills")
        if t.feature:
            parts.append(t.feature.replace("FEATURE_", ""))
        if t.resource:
            res_label = t.resource.replace("RESOURCE_", "")
            if t.resource_class == "strategic":
                res_label += "*"
            elif t.resource_class == "luxury":
                res_label += "+"
            parts.append(f"[{res_label}]")
        if t.is_river:
            parts.append("River")
        if t.is_coastal:
            parts.append("Coast")
        if t.is_fresh_water and not t.is_river:
            # Fresh water from lake/oasis (river already implies fresh water)
            parts.append("FreshWater")
        if t.improvement:
            imp_label = t.improvement.replace("IMPROVEMENT_", "")
            if t.is_pillaged:
                imp_label += " PILLAGED"
            parts.append(f"({imp_label})")
        if t.route_type >= 0:
            route_name = "Railroad" if t.route_type == 4 else "Road"
            parts.append(f"({route_name})")
        if t.district:
            parts.append(f"[{t.district.replace('DISTRICT_', '')}]")
        if t.wonder:
            w_label = t.wonder.replace("BUILDING_", "")
            w_state = "" if t.wonder_complete else " (under construction)"
            parts.append(f"[Wonder:{w_label}{w_state}]")
        if t.is_cliff:
            parts.append("Cliffs")
        if t.is_submerged:
            parts.append("SUBMERGED")
        elif t.is_flooded:
            parts.append("FLOODED")
        elif t.lowland_level >= 0:
            parts.append(f"Lowland({t.lowland_level + 1}m)")
        if t.appeal is not None:
            parts.append(f"App:{t.appeal:+d}")
        if t.continent:
            parts.append(f"Cont:{t.continent}")
        if t.yields:
            f, p, g = t.yields[0], t.yields[1], t.yields[2]
            yield_str = f"F:{f} P:{p}"
            if g > 0:
                yield_str += f" G:{g}"
            # Include science/culture/faith only if non-zero
            for label, val in [
                ("S", t.yields[3]),
                ("C", t.yields[4]),
                ("Fa", t.yields[5]),
            ]:
                if val > 0:
                    yield_str += f" {label}:{val}"
            parts.append(f"{{{yield_str}}}")
        if t.owner_id < 0:
            owner = ""
        elif t.owner_name:
            label = t.owner_name.replace(":CS", " [City-State]")
            owner = f" (owned by {label})"
        else:
            owner = f" (owned by player {t.owner_id})"
        vis_tag = ""
        if t.visibility == "revealed":
            vis_tag = " [fog]"
        unit_str = ""
        if t.units:
            unit_str = f" **[{', '.join(t.units)}]**"
        own_str = ""
        if t.own_units:
            own_str = f" [my: {', '.join(t.own_units)}]"
        mv_str = ""
        if t.movement_cost > 1:
            mv_str = f" [mv:{t.movement_cost}]"
        lines.append(
            f"  ({t.x},{t.y}): {' '.join(parts)}{owner}{vis_tag}{mv_str}{own_str}{unit_str}"
        )
    return "\n".join(lines)


def narrate_strategic_map(data: lq.StrategicMapData) -> str:
    dir_names = ["N", "NE", "SE", "S", "SW", "NW"]
    lines = ["=== STRATEGIC MAP ===", ""]

    # Fog boundaries
    lines.append("FOG BOUNDARIES (distance to unexplored, -1 = fully explored):")
    for fb in data.fog_boundaries:
        dir_strs = []
        explore_dirs = []
        for i, d in enumerate(fb.fog_distances):
            label = dir_names[i] if i < len(dir_names) else f"D{i}"
            if d == -1:
                dir_strs.append(f"{label}:clear")
            else:
                dir_strs.append(f"{label}:{d}")
                if d <= 5:
                    explore_dirs.append(label)
        suffix = ""
        if explore_dirs:
            suffix = f" <- EXPLORE {'/'.join(explore_dirs)}!"
        lines.append(
            f"  {fb.city_name} ({fb.city_x},{fb.city_y}): {' '.join(dir_strs)}{suffix}"
        )

    # Unclaimed resources
    luxuries = [r for r in data.unclaimed_resources if "LUXURY" in r.resource_class]
    strategics = [
        r for r in data.unclaimed_resources if "STRATEGIC" in r.resource_class
    ]
    if luxuries or strategics:
        lines.append("")
        lines.append("UNCLAIMED RESOURCES (revealed, unowned):")
        for r in luxuries:
            name = r.resource_type.replace("RESOURCE_", "")
            lines.append(f"  {name}+ at ({r.x},{r.y}) — luxury")
        for r in strategics:
            name = r.resource_type.replace("RESOURCE_", "")
            lines.append(f"  {name}* at ({r.x},{r.y}) — strategic")
    elif not data.fog_boundaries:
        lines.append("\nNo data available.")

    return "\n".join(lines)


def narrate_settle_candidates(candidates: list[lq.SettleCandidate]) -> str:
    if not candidates:
        return "No valid settle locations found within 5 tiles."
    lines = [f"Top {len(candidates)} settle locations:"]
    _WATER = {"fresh": "fresh water", "coast": "coast", "none": "no water"}
    for i, c in enumerate(candidates, 1):
        water = _WATER.get(c.water_type, c.water_type)
        loy_warn = ""
        if c.loyalty_pressure < -1:
            loy_warn = (
                f" | !! Loyalty: ~{c.loyalty_pressure:+.0f}/turn (enemy pressure)"
            )
        header = f"  #{i} ({c.x},{c.y}): Score {c.score:.0f} — F:{c.total_food} P:{c.total_prod} — {water}, defense:{c.defense_score}{loy_warn}"
        lines.append(header)
        if c.resources:
            # Format: [S] IRON, [L] DIAMONDS, [B] WHEAT
            res_parts = []
            for r in c.resources:
                if ":" in r:
                    prefix, name = r.split(":", 1)
                    res_parts.append(f"[{prefix}] {name}")
                else:
                    res_parts.append(r)
            lines.append(f"     {', '.join(res_parts)}")
    return "\n".join(lines)


def narrate_empire_resources(
    stockpiles: list[lq.ResourceStockpile],
    owned: list[lq.OwnedResource],
    nearby: list[lq.NearbyResource],
    luxuries: dict[str, int],
) -> str:
    if not stockpiles and not owned and not nearby and not luxuries:
        return "No resources found in or near your empire."
    _CLASS_PREFIX = {"strategic": "S", "luxury": "L", "bonus": "B"}
    lines = ["Empire Resources:"]
    # Strategic stockpiles
    visible_strats = [s for s in stockpiles]
    if visible_strats:
        lines.append("\nStrategic Stockpiles:")
        for s in visible_strats:
            net = s.per_turn - s.demand
            net_str = f"+{net}" if net >= 0 else str(net)
            parts = [f"  {s.name}: {s.amount}/{s.cap} ({net_str}/turn)"]
            details = []
            if s.per_turn > 0:
                details.append(f"income {s.per_turn}")
            if s.imported > 0:
                details.append(f"import {s.imported}")
            if s.demand > 0:
                details.append(f"demand {s.demand}")
            if details:
                parts.append(f" [{', '.join(details)}]")
            lines.append("".join(parts))
    # Luxury summary (distinguish home-improved tradeable surplus vs imported copies + Monopolies)
    if luxuries:
        home_lux_counts: dict[str, int] = {}
        mono_by_lux: dict[str, str] = {}
        for r in owned:
            if r.resource_class == "luxury":
                if r.improved and not r.pillaged:
                    home_lux_counts[r.name] = home_lux_counts.get(r.name, 0) + 1
                if r.monopoly_info:
                    mono_by_lux[r.name] = r.monopoly_info
        lines.append("\nLuxury Resources:")
        for name, count in sorted(luxuries.items()):
            home_cnt = home_lux_counts.get(name, 0)
            imp_cnt = max(0, count - home_cnt)
            surplus = max(0, home_cnt - 1)
            tags = []
            if surplus > 0:
                tags.append(f"{surplus} tradeable")
            if imp_cnt > 0:
                tags.append(f"{imp_cnt} imported (not tradeable)")
            if name in mono_by_lux:
                tags.append(f"global: {mono_by_lux[name]}")
            extra = f" ({'; '.join(tags)})" if tags else ""
            lines.append(f"  {name}: {count}{extra}")
    # Owned tile resources grouped by class
    for cls, label in [
        ("strategic", "Strategic Tiles"),
        ("luxury", "Luxury Tiles"),
        ("bonus", "Bonus Tiles"),
    ]:
        items = [r for r in owned if r.resource_class == cls]
        if not items:
            continue
        lines.append(f"\n{label}:")
        for r in items:
            imp_tag = f" [{r.improvement_type}]" if r.improvement_type else ""
            if r.pillaged:
                lines.append(
                    f"  !! {r.name} — PILLAGED{imp_tag} at ({r.x},{r.y}) — needs builder repair!"
                )
            elif r.improved:
                lines.append(f"  {r.name} — improved{imp_tag} at ({r.x},{r.y})")
            elif cls in ("luxury", "strategic"):
                lines.append(
                    f"  !! {r.name} — UNIMPROVED at ({r.x},{r.y}) — needs builder!"
                )
            else:
                lines.append(f"  {r.name} — UNIMPROVED at ({r.x},{r.y})")
    # Nearby unclaimed
    if nearby:
        lines.append("\nNearby Unclaimed:")
        for r in nearby:
            prefix = _CLASS_PREFIX.get(r.resource_class, "?")
            lines.append(
                f"  [{prefix}] {r.name} at ({r.x},{r.y}) — {r.distance} tiles from {r.nearest_city}"
            )
    return "\n".join(lines)


def narrate_diplomacy(civs: list[lq.CivInfo]) -> str:
    if not civs:
        return "No known civilizations."
    lines = [f"{len(civs)} civilizations:"]
    for c in civs:
        if not c.has_met:
            lines.append(f"  {c.civ_name} ({c.leader_name}) — not met")
            continue
        # Header with state and score
        war_str = " **AT WAR**" if c.is_at_war else ""
        if c.alliance_type:
            level_str = f" Lv{c.alliance_level}" if c.alliance_level > 0 else ""
            alliance_str = f" ({c.alliance_type} alliance{level_str})"
        else:
            alliance_str = ""
        lines.append(
            f"  {c.civ_name} ({c.leader_name}) — {c.diplomatic_state} ({c.relationship_score:+d}){war_str}{alliance_str} [player {c.player_id}]"
        )
        # City details
        if c.num_cities > 0:
            if c.visible_cities:
                city_parts = []
                for vc in c.visible_cities:
                    loy_warn = ""
                    if vc.loyalty_per_turn < -0.5 or vc.loyalty < 50:
                        loy_warn = (
                            f" !! loy {vc.loyalty:.0f} ({vc.loyalty_per_turn:+.1f}/t)"
                        )
                    walls_str = " [walls]" if vc.has_walls else ""
                    city_parts.append(
                        f"{vc.name} pop {vc.population} ({vc.x},{vc.y}){walls_str}{loy_warn}"
                    )
                hidden = c.num_cities - len(c.visible_cities)
                fog_str = f" + {hidden} in fog" if hidden > 0 else ""
                lines.append(
                    f"    Cities ({c.num_cities}): {'; '.join(city_parts)}{fog_str}"
                )
            else:
                lines.append(f"    Cities: {c.num_cities} (all in fog)")
        # Military strength comparison
        if c.military_strength > 0:
            # Find our military strength from the MILITARY line (stored per-civ parse)
            our_mil = getattr(c, "_our_military", 0)
            if our_mil > 0:
                ratio = c.military_strength / our_mil
                ratio_str = f" ({ratio:.1f}x)" if ratio >= 1.2 or ratio <= 0.8 else ""
                threat_flag = ""
                if ratio >= 1.5 and c.diplomatic_state in (
                    "UNFRIENDLY",
                    "DENOUNCED",
                    "WAR",
                ):
                    threat_flag = " !! MILITARY THREAT"
                elif ratio >= 2.0:
                    threat_flag = " !! MUCH STRONGER"
                lines.append(
                    f"    Military: {c.military_strength} vs our {our_mil}{ratio_str}{threat_flag}"
                )
            else:
                lines.append(f"    Military: {c.military_strength}")
        # Access: diplomatic visibility, delegations/embassies, open borders, grievances (both signs)
        _VIS_NAMES = {0: "None", 1: "Limited", 2: "Open", 3: "Secret", 4: "Top Secret"}
        access = [f"visibility: {_VIS_NAMES.get(c.access_level, str(c.access_level))}"]
        if c.has_delegation:
            access.append("we have delegation")
        if c.they_have_delegation:
            access.append("they have delegation")
        if c.has_embassy:
            access.append("we have embassy")
        if c.they_have_embassy:
            access.append("they have embassy")
        if c.we_have_open_borders:
            access.append("we have Open Borders")
        if c.they_have_open_borders:
            access.append("they have Open Borders")
        if c.grievances > 0:
            access.append(f"grievances: +{c.grievances} against them")
        elif c.grievances < 0:
            access.append(f"grievances: {abs(c.grievances)} against us")
        if access:
            lines.append(f"    Access: {', '.join(access)}")
        if c.agreement_timers:
            lines.append(f"    Timers: {', '.join(c.agreement_timers)}")
        if c.casus_belli:
            lines.append(f"    Casus Belli: {', '.join(c.casus_belli)}")
        if c.third_party_wars:
            lines.append(f"    At war with: {', '.join(c.third_party_wars)}")
        if c.third_party_alliances:
            lines.append(f"    Allied with: {', '.join(c.third_party_alliances)}")
        # Relationship modifiers
        if c.modifiers:
            for m in c.modifiers:
                lines.append(f"    {m.score:+d} {m.text}")
        # Defensive pacts
        if c.defensive_pacts:
            pact_names = []
            for pid in c.defensive_pacts:
                # Find the civ name for this player ID
                pact_civ = next((ci for ci in civs if ci.player_id == pid), None)
                if pact_civ:
                    pact_names.append(f"{pact_civ.civ_name} (player {pid})")
                else:
                    pact_names.append(f"player {pid}")
            lines.append(f"    !! DEFENSIVE PACTS with: {', '.join(pact_names)}")
        # Agendas
        if c.agendas:
            for a in c.agendas:
                if a.name == "???":
                    lines.append(f"    Agenda: [Hidden] — {a.description}")
                else:
                    prefix = "[Hidden] " if a.category == "HIDDEN" else ""
                    lines.append(f"    Agenda: {prefix}{a.name} — {a.description}")
        # Available actions
        if c.available_actions:
            actions_str = ", ".join(
                a.replace("_", " ").title() for a in c.available_actions
            )
            lines.append(f"    Can: {actions_str}")
    return "\n".join(lines)


def narrate_diplomacy_sessions(sessions: list[lq.DiplomacySession]) -> str:
    if not sessions:
        return "No pending diplomacy sessions."
    lines = [f"{len(sessions)} pending diplomacy session(s):"]
    for s in sessions:
        lines.append(
            f"  {s.other_civ_name} ({s.other_leader_name}) — "
            f"session {s.session_id}, player {s.other_player_id}"
        )
        if s.dialogue_text:
            lines.append(f'  Says: "{s.dialogue_text}"')
        if s.reason_text:
            lines.append(f"  Reason: {s.reason_text}")
        if s.buttons:
            lines.append(f"  Buttons: {s.buttons}")
        # Phase-appropriate guidance
        if s.deal_summary:
            lines.append(f"  Deal: {s.deal_summary}")
            lines.append(
                f"  This is a DEAL proposal — use respond_to_trade(other_player_id={s.other_player_id}, accept=True/False)"
            )
        elif s.buttons == "GOODBYE":
            lines.append(
                "  Phase: GOODBYE — respond with POSITIVE or NEGATIVE (auto-closes)"
            )
        else:
            lines.append("  Respond with: POSITIVE (friendly) or NEGATIVE (dismissive)")
    return "\n".join(lines)


def narrate_tech_civics(tc: lq.TechCivicStatus) -> str:
    lines = []
    completed = ""
    if tc.completed_tech_count > 0 or tc.completed_civic_count > 0:
        completed = f" | Completed: {tc.completed_tech_count} techs, {tc.completed_civic_count} civics"
    if tc.current_research != "None":
        lines.append(
            f"Researching: {tc.current_research} ({tc.current_research_turns} turns){completed}"
        )
    else:
        lines.append(f"No technology being researched!{completed}")
    if tc.current_civic != "None":
        lines.append(f"Civic: {tc.current_civic} ({tc.current_civic_turns} turns)")
    else:
        lines.append("No civic being progressed!")
    if tc.completed_techs:
        lines.append(f"Completed techs ({len(tc.completed_techs)}): {', '.join(tc.completed_techs)}")
    if tc.completed_civics:
        lines.append(f"Completed civics ({len(tc.completed_civics)}): {', '.join(tc.completed_civics)}")
    if tc.available_techs:
        lines.append("\nAvailable techs:")
        for t in sorted(tc.available_techs, key=lambda x: x.turns):
            boost_str = f" BOOSTED({t.boost_pct}%)" if t.boosted else ""
            boost_desc = (
                f" [Eureka ({t.boost_pct}%): {t.boost_desc}]"
                if (t.boost_desc and not t.boosted)
                else ""
            )
            unlocks = f" -> {t.unlocks}" if t.unlocks else ""
            era_str = f" [{t.era.replace('ERA_', '')}]" if t.era else ""
            prereq_str = f" (needs: {t.prereqs})" if t.prereqs else ""
            flag = " !! GRAB THIS" if 0 <= t.turns <= 2 else ""
            cost_str = f"cost {t.cost}, " if t.cost > 0 else ""
            lines.append(
                f"  {t.name} ({t.tech_type}){era_str} — {cost_str}{t.progress_pct}%, {t.turns} turns{boost_str}{boost_desc}{unlocks}{prereq_str}{flag}"
            )
    if tc.available_civics:
        lines.append("\nAvailable civics:")
        for c in sorted(tc.available_civics, key=lambda x: x.turns):
            boost_str = f" BOOSTED({c.boost_pct}%)" if c.boosted else ""
            boost_desc = (
                f" [Inspiration ({c.boost_pct}%): {c.boost_desc}]"
                if (c.boost_desc and not c.boosted)
                else ""
            )
            unlocks = f" -> {c.unlocks}" if c.unlocks else ""
            era_str = f" [{c.era.replace('ERA_', '')}]" if c.era else ""
            prereq_str = f" (needs: {c.prereqs})" if c.prereqs else ""
            flag = " !! GRAB THIS" if 0 <= c.turns <= 2 else ""
            cost_str = f"cost {c.cost}, " if c.cost > 0 else ""
            lines.append(
                f"  {c.name} ({c.civic_type}){era_str} — {cost_str}{c.progress_pct}%, {c.turns} turns{boost_str}{boost_desc}{unlocks}{prereq_str}{flag}"
            )
    era_order = [
        "ERA_ANCIENT",
        "ERA_CLASSICAL",
        "ERA_MEDIEVAL",
        "ERA_RENAISSANCE",
        "ERA_INDUSTRIAL",
        "ERA_MODERN",
        "ERA_ATOMIC",
        "ERA_INFORMATION",
        "ERA_FUTURE",
    ]
    era_rank = {e: i for i, e in enumerate(era_order)}

    if tc.locked_techs:
        lines.append("\nLocked techs (prerequisites missing):")
        by_era: dict[str, list[str]] = {}
        for lt in tc.locked_techs:
            era = lt.era or "UNKNOWN"
            boost = " BOOSTED" if lt.boosted else ""
            boost_desc = (
                f" [Eureka: {lt.boost_desc}]"
                if (lt.boost_desc and not lt.boosted)
                else ""
            )
            cost_str = f" [cost {lt.cost}]" if lt.cost > 0 else ""
            unlock_str = f" -> {lt.unlocks}" if lt.unlocks else ""
            line = f"  {lt.name} ({lt.tech_type}){cost_str} — needs: {', '.join(lt.missing_prereqs)}{boost}{boost_desc}{unlock_str}"
            by_era.setdefault(era, []).append(line)
        for era in sorted(by_era, key=lambda e: era_rank.get(e, 99)):
            label = era.replace("ERA_", "")
            lines.append(f"  -- {label} --")
            lines.extend(by_era[era])

    if tc.locked_civics:
        lines.append("\nLocked civics (prerequisites missing):")
        by_era_c: dict[str, list[str]] = {}
        for lc in tc.locked_civics:
            era = lc.era or "UNKNOWN"
            boost = " BOOSTED" if lc.boosted else ""
            boost_desc = (
                f" [Inspiration: {lc.boost_desc}]"
                if (lc.boost_desc and not lc.boosted)
                else ""
            )
            cost_str = f" [cost {lc.cost}]" if lc.cost > 0 else ""
            unlock_str = f" -> {lc.unlocks}" if lc.unlocks else ""
            line = f"  {lc.name} ({lc.civic_type}){cost_str} — needs: {', '.join(lc.missing_prereqs)}{boost}{boost_desc}{unlock_str}"
            by_era_c.setdefault(era, []).append(line)
        for era in sorted(by_era_c, key=lambda e: era_rank.get(e, 99)):
            label = era.replace("ERA_", "")
            lines.append(f"  -- {label} --")
            lines.extend(by_era_c[era])

    return "\n".join(lines)


def narrate_pending_deals(deals: list[lq.PendingDeal]) -> str:
    if not deals:
        return "No pending trade deals."
    lines = [f"{len(deals)} pending trade deal(s):"]
    for d in deals:
        lines.append(
            f"\n  From: {d.other_player_name} ({d.other_leader_name}) [player {d.other_player_id}]"
        )

        # Detect mutual items (same name on both sides — alliances, open borders, joint wars)
        their_names = {i.name for i in d.items_from_them}
        our_names = {i.name for i in d.items_from_us}
        mutual_names = their_names & our_names

        mutual = [i for i in d.items_from_them if i.name in mutual_names]
        their_only = [i for i in d.items_from_them if i.name not in mutual_names]
        our_only = [i for i in d.items_from_us if i.name not in mutual_names]

        if mutual:
            lines.append("  Mutual:")
            for item in mutual:
                dur = f" for {item.duration} turns" if item.duration > 0 else ""
                lines.append(f"    = {item.name}{dur}")
        if their_only:
            lines.append("  They offer:")
            for item in their_only:
                dur = f" for {item.duration} turns" if item.duration > 0 else ""
                amt = (
                    f" x{item.amount}"
                    if item.amount > 1 or item.item_type == "GOLD"
                    else ""
                )
                lines.append(f"    + {item.name}{amt}{dur}")
        if our_only:
            lines.append("  They want:")
            for item in our_only:
                dur = f" for {item.duration} turns" if item.duration > 0 else ""
                amt = (
                    f" x{item.amount}"
                    if item.amount > 1 or item.item_type == "GOLD"
                    else ""
                )
                lines.append(f"    - {item.name}{amt}{dur}")
        lines.append(
            f"  -> respond_to_trade(other_player_id={d.other_player_id}, accept=True/False)"
        )
    return "\n".join(lines)


def narrate_deal_options(opts: lq.DealOptions) -> str:
    lines = [
        f"Trade options with {opts.other_civ_name} (player {opts.other_player_id}):"
    ]
    lines.append("\nEconomy:")
    lines.append(
        f"  Our gold: {opts.our_gold} ({opts.our_gpt:+d}/turn) | Favor: {opts.our_favor}"
    )
    lines.append(
        f"  Their gold: {opts.their_gold} ({opts.their_gpt:+d}/turn) | Favor: {opts.their_favor}"
    )
    if opts.our_luxuries or opts.our_strategics:
        lines.append("\nOur tradeable resources:")
        if opts.our_luxuries:
            lines.append(f"  Luxuries: {', '.join(opts.our_luxuries)}")
        if opts.our_strategics:
            lines.append(f"  Strategics: {', '.join(opts.our_strategics)}")
    if opts.their_luxuries or opts.their_strategics:
        lines.append("\nTheir tradeable resources:")
        if opts.their_luxuries:
            lines.append(f"  Luxuries: {', '.join(opts.their_luxuries)}")
        if opts.their_strategics:
            lines.append(f"  Strategics: {', '.join(opts.their_strategics)}")
    if opts.our_cities:
        lines.append(f"\nOur cities ({len(opts.our_cities)}):")
        for c in opts.our_cities:
            cap = " (CAPITAL)" if c.is_capital else ""
            lines.append(f"  {c.name} (id={c.city_id}, pop {c.population}){cap}")
    if opts.their_cities:
        lines.append(f"\nTheir cities ({len(opts.their_cities)}):")
        for c in opts.their_cities:
            cap = " (CAPITAL)" if c.is_capital else ""
            lines.append(f"  {c.name} (id={c.city_id}, pop {c.population}){cap}")
    if opts.our_great_works or opts.their_great_works:
        lines.append("\nGreat Works:")
        if opts.our_great_works:
            lines.append(f"  Ours: {', '.join(opts.our_great_works)}")
        if opts.their_great_works:
            lines.append(f"  Theirs: {', '.join(opts.their_great_works)}")
    lines.append("\nAgreements:")
    ob_status = "active" if opts.has_open_borders else "not active (available)"
    lines.append(f"  Open borders: {ob_status}")
    if opts.current_alliance:
        lines.append(f"  Alliance: {opts.current_alliance} (active)")
    elif opts.alliance_eligible:
        lines.append(
            "  Alliance: eligible (MILITARY, RESEARCH, CULTURAL, ECONOMIC, RELIGIOUS)"
        )
    else:
        lines.append(
            "  Alliance: not eligible (requires declared friendship + Diplomatic Service civic)"
        )
    return "\n".join(lines)


def _describe_trade_item(item: lq.TestTradeItem) -> str:
    """Human-readable description of a trade deal item."""
    if item.item_type == "GOLD":
        if item.duration > 0:
            return f"{item.amount} gold/turn ({item.duration} turns)"
        return f"{item.amount} gold"
    elif item.item_type == "RESOURCE":
        name = item.value_id.replace("RESOURCE_", "").replace("_", " ").title()
        dur = f" ({item.duration} turns)" if item.duration > 0 else ""
        amt = f" x{item.amount}" if item.amount > 1 else ""
        return f"{name}{amt}{dur}"
    elif item.item_type == "AGREEMENT":
        sub = item.subtype_id.replace("DIPLOACTION_", "").replace("_", " ").title()
        return sub
    elif item.item_type == "FAVOR":
        return f"{item.amount} diplomatic favor"
    elif item.item_type == "CITY":
        return f"City (id={item.value_id})"
    return f"{item.item_type} ({item.amount})"


def narrate_test_trade(result: lq.TestTradeResult) -> str:
    lines = [
        f"Trade test with {result.other_civ_name} (player {result.other_player_id}):"
    ]

    our_proposed = [i for i in result.proposed if i.side == "US"]
    their_proposed = [i for i in result.proposed if i.side == "THEM"]
    lines.append("\nYour proposal:")
    if our_proposed:
        lines.append(
            "  We offer: " + ", ".join(_describe_trade_item(i) for i in our_proposed)
        )
    if their_proposed:
        lines.append(
            "  We request: "
            + ", ".join(_describe_trade_item(i) for i in their_proposed)
        )

    if result.rejected:
        lines.append("\nAI response: REJECTED — will not trade at all")
    else:
        our_counter = [i for i in result.counter if i.side == "US"]
        their_counter = [i for i in result.counter if i.side == "THEM"]
        # Check if counter matches proposal
        proposed_key = sorted(
            (i.side, i.item_type, i.amount, i.duration) for i in result.proposed
        )
        counter_key = sorted(
            (i.side, i.item_type, i.amount, i.duration) for i in result.counter
        )
        if proposed_key == counter_key:
            lines.append(
                "\nAI response: ACCEPTABLE — this deal would be accepted as-is"
            )
        else:
            lines.append("\nAI counter-offer (what they consider fair):")
            if our_counter:
                lines.append(
                    "  We give: "
                    + ", ".join(_describe_trade_item(i) for i in our_counter)
                )
            if their_counter:
                lines.append(
                    "  They give: "
                    + ", ".join(_describe_trade_item(i) for i in their_counter)
                )
            lines.append(
                "\nAdjust your proposal to match or exceed the counter-offer, then use mode='send' to commit."
            )

    return "\n".join(lines)


def narrate_policies(gov: lq.GovernmentStatus) -> str:
    lines = [f"Government: {gov.government_name} ({gov.government_type})"]
    if gov.inherent_bonus:
        lines.append(f"  Inherent bonus: {gov.inherent_bonus}")
    if gov.accumulated_bonus:
        lines.append(f"  Legacy bonus: {gov.accumulated_bonus}")
    if gov.policy_change_made:
        lines.append("  Policy swap status: ALREADY CHANGED this turn")
    elif gov.policy_change_free:
        lines.append("  Policy swap status: FREE this turn")
    elif gov.unlock_policies_cost > 0:
        lines.append(
            f"  Policy swap status: LOCKED (unlocking costs {gov.unlock_policies_cost} gold)"
        )
    if gov.can_change_government and not gov.government_change_made:
        lines.append(
            "  Government change available — call get_governments() to compare options."
        )

    if gov.slots:
        lines.append(f"\n{len(gov.slots)} policy slots:")
        for s in gov.slots:
            slot_label = s.slot_type.replace("SLOT_", "").title()
            if s.current_policy:
                desc_str = f" — {s.description}" if s.description else ""
                lines.append(
                    f"  Slot {s.slot_index} ({slot_label}): {s.current_policy_name} ({s.current_policy}){desc_str}"
                )
            else:
                lines.append(f"  Slot {s.slot_index} ({slot_label}): EMPTY")

    if gov.available_policies:
        by_type: dict[str, list[lq.PolicyInfo]] = {}
        for p in gov.available_policies:
            by_type.setdefault(p.slot_type, []).append(p)
        lines.append("\nAll unlocked policies:")
        for slot_type in [
            "SLOT_MILITARY",
            "SLOT_ECONOMIC",
            "SLOT_DIPLOMATIC",
            "SLOT_WILDCARD",
            "SLOT_GREAT_PERSON",
        ]:
            policies = by_type.get(slot_type, [])
            if policies:
                label = slot_type.replace("SLOT_", "").title()
                lines.append(f"  {label}:")
                for p in policies:
                    tag = " [SLOTTED]" if p.is_slotted else ""
                    lines.append(f"    {p.name} ({p.policy_type}){tag}: {p.description}")

    lines.append(
        "\nUse set_policies with slot assignments, e.g. '0=POLICY_AGOGE,1=POLICY_URBAN_PLANNING'"
    )
    lines.append("Wildcard slots can accept any policy type.")
    return "\n".join(lines)


def narrate_governments(govs: list[lq.GovernmentOption]) -> str:
    if not govs:
        return "No unlocked governments found."
    lines = [f"Unlocked Governments ({len(govs)}):"]
    for g in govs:
        cur_tag = " [CURRENT]" if g.is_current else ""
        tier_tag = f" ({g.tier.replace('GOVERNMENT_', '').replace('_', ' ').title()})" if g.tier else ""
        # Summarize slot counts e.g. 2M/1E/1D/2W
        counts: dict[str, int] = {}
        for s in g.slots:
            short = s.replace("SLOT_", "").title()
            counts[short] = counts.get(short, 0) + 1
        slot_summary = ", ".join(f"{cnt} {k}" for k, cnt in counts.items())
        anarchy_warn = (
            f" !! ANARCHY WARNING: {g.anarchy_turns} turns (previously adopted)"
            if g.anarchy_turns > 0
            else ""
        )
        lines.append(f"\n  {g.name} ({g.government_type}){tier_tag}{cur_tag}{anarchy_warn}")
        lines.append(f"    Slots ({len(g.slots)}): {slot_summary}")
        if g.inherent_bonus:
            lines.append(f"    Inherent: {g.inherent_bonus}")
        if g.accumulated_bonus:
            lines.append(f"    Legacy: {g.accumulated_bonus}")
    lines.append("\nUse change_government(government_type) to switch.")
    return "\n".join(lines)


def narrate_governors(gov: lq.GovernorStatus) -> str:
    lines = [
        f"Governor Points: {gov.points_available} available, {gov.points_spent} spent"
    ]
    if gov.can_appoint:
        lines.append("** Can appoint a new governor! **")
    if gov.joined_secret_society:
        lines.append(
            f"Secret Society: {gov.joined_secret_society} (joined — other societies locked)"
        )
    discovered_societies = [g for g in gov.available_to_appoint if g.is_secret_society]
    if discovered_societies:
        names = ", ".join(f"{g.name} ({g.governor_type})" for g in discovered_societies)
        lines.append(
            f"Discovered Secret Societies available to join: {names} "
            "(optional — joining permanently locks out other societies; you may also appoint a regular governor or save points)"
        )

    if gov.appointed:
        lines.append(f"\nAppointed ({len(gov.appointed)}):")
        for g in gov.appointed:
            if g.is_secret_society:
                lines.append(
                    f"  {g.name} ({g.governor_type}) — Secret Society (empire-wide, no city assignment needed)"
                )
            elif g.assigned_city_id >= 0:
                est = (
                    " (established)"
                    if g.is_established
                    else f" ({g.turns_to_establish} turns to establish)"
                )
                lines.append(
                    f"  {g.name} ({g.governor_type}) — {g.assigned_city_name}{est}"
                )
            else:
                lines.append(f"  {g.name} ({g.governor_type}) — Unassigned")
            if g.owned_promotions:
                owned_str = ", ".join(f"{p.name} ({p.promotion_type})" for p in g.owned_promotions)
                lines.append(f"    Owned promotions: {owned_str}")
            if g.available_promotions:
                lines.append("    Available promotions:")
                for p in sorted(g.available_promotions, key=lambda x: (x.level, x.column)):
                    pre = f" [requires: {', '.join(p.prereqs)}]" if p.prereqs else ""
                    era = (
                        f" [unlocks in {p.era_required.replace('ERA_', '').title()} Era]"
                        if p.era_required
                        else ""
                    )
                    lines.append(
                        f"      L{p.level} {p.name} ({p.promotion_type}){pre}{era}: {p.description}"
                    )

    if gov.available_to_appoint:
        lines.append(f"\nAvailable to appoint ({len(gov.available_to_appoint)}):")
        for g in gov.available_to_appoint:
            tag = (
                " [SECRET SOCIETY — discovered, empire-wide, no city assignment; joining locks out other societies]"
                if g.is_secret_society
                else ""
            )
            lines.append(f"  {g.name} — {g.title} ({g.governor_type}){tag}")
            if g.description:
                lines.append(f"    {g.description}")
            if g.base_ability:
                lines.append(f"    Base: {g.base_ability} — {g.base_ability_desc}")
            if g.promotions:
                for p in sorted(g.promotions, key=lambda x: (x.level, x.column)):
                    lines.append(
                        f"    L{p.level}: {p.name} ({p.promotion_type}) — {p.description}"
                    )

    lines.append(
        "\nUse appoint_governor/assign_governor/promote_governor(governor_type, promotion_type)."
    )
    return "\n".join(lines)


def narrate_unit_promotions(status: lq.UnitPromotionStatus) -> str:
    if not status.promotions:
        return f"No promotions available for {status.unit_type} (id:{status.unit_id})."
    lines = [f"Promotions for {status.unit_type} (id:{status.unit_id}):"]
    for p in status.promotions:
        lines.append(f"  {p.name} ({p.promotion_type}): {p.description}")
    lines.append("\nUse promote_unit(unit_id, promotion_type) to apply.")
    return "\n".join(lines)


def narrate_city_states(status: lq.EnvoyStatus) -> str:
    inf_str = (
        f" | Influence: {status.influence_points:.0f}/{status.influence_threshold} (+{status.influence_per_turn:.1f}/t)"
        if status.influence_threshold > 0
        else ""
    )
    lines = [f"Envoy tokens available: {status.tokens_available}{inf_str}"]
    if not status.city_states:
        lines.append("No known city-states.")
    else:
        lines.append(f"\n{len(status.city_states)} known city-states:")
        for cs in status.city_states:
            suz_cnt = f" ({cs.suzerain_envoys} envoys)" if cs.suzerain_envoys > 0 else ""
            suz = f" | Suzerain: {cs.suzerain_name}{suz_cnt}" if cs.suzerain_id >= 0 else ""
            war = " **AT WAR**" if cs.at_war else ""
            can = (
                " [can send]"
                if cs.can_send_envoy and status.tokens_available > 0
                else ""
            )
            levy = f" | Levy: {cs.levy_cost}g" if cs.levy_cost > 0 else ""
            lines.append(
                f"  {cs.name} ({cs.city_state_type}) — our envoys: {cs.envoys_sent}{suz}{war}{can}{levy} [player {cs.player_id}]"
            )
            if cs.quest:
                lines.append(f"    Quest: {cs.quest}")
            if cs.rival_envoys:
                lines.append(f"    Met rival envoys: {', '.join(cs.rival_envoys)}")
            if cs.suzerain_bonus:
                lines.append(f"    Suzerain bonus: {cs.suzerain_bonus}")
    if status.tokens_available > 0:
        lines.append("\nUse send_envoy(player_id) to send an envoy.")
    if getattr(status, "free_cities", None):
        lines.append(
            "\nRevealed Free Cities (independent hostile faction, not a city-state; cannot receive envoys):"
        )
        for fc in status.free_cities:
            lines.append(f"  {fc.name} at ({fc.x},{fc.y}), pop {fc.population}")
    return "\n".join(lines)


def narrate_pantheon_status(status: lq.PantheonStatus) -> str:
    lines = []
    if status.has_pantheon:
        lines.append(
            f"Pantheon: {status.current_belief_name} ({status.current_belief})"
        )
        lines.append(f"Faith: {status.faith_balance:.0f}")
    else:
        lines.append(
            f"No pantheon selected. Faith: {status.faith_balance:.0f}/{status.min_faith} needed"
        )
        if status.available_beliefs:
            lines.append(f"\n{len(status.available_beliefs)} available beliefs:")
            for b in status.available_beliefs:
                lines.append(f"  {b.name} ({b.belief_type}): {b.description}")
            lines.append("\nUse choose_pantheon(belief_type) to found a pantheon.")
        elif status.faith_balance < status.min_faith:
            lines.append(
                f"Need {status.min_faith - status.faith_balance:.0f} more faith before pantheon selection opens."
            )
        else:
            lines.append("No beliefs available (all taken or insufficient faith).")
    return "\n".join(lines)


def narrate_religion_founding_status(status: lq.ReligionFoundingStatus) -> str:
    lines = []
    if status.has_religion:
        lines.append(f"Religion: {status.religion_name} ({status.religion_type})")
        lines.append(f"Faith: {status.faith_balance:.0f}")
        lines.append("You have already founded a religion.")
    else:
        lines.append(f"No religion founded. Faith: {status.faith_balance:.0f}")
        if status.pantheon_index >= 0:
            lines.append(f"Pantheon: index {status.pantheon_index}")
        else:
            lines.append("No pantheon selected.")

        if status.available_religions:
            lines.append(f"\nAvailable religions ({len(status.available_religions)}):")
            for rtype, rname in status.available_religions:
                lines.append(f"  {rname} ({rtype})")

        for cls_name, beliefs in status.beliefs_by_class.items():
            short = cls_name.replace("BELIEF_CLASS_", "").title()
            lines.append(f"\n{short} beliefs ({len(beliefs)}):")
            for b in beliefs:
                lines.append(f"  {b.name} ({b.belief_type}): {b.description}")

        if status.available_religions and status.beliefs_by_class:
            lines.append(
                "\nUse found_religion(religion_type, follower_belief, founder_belief) "
                "after your Great Prophet has activated on a Holy Site."
            )
    if status.founded_religions:
        lines.append(f"\nWorld Religions ({len(status.founded_religions)}):")
        for fr in status.founded_religions:
            lines.append(f"  {fr}")
    return "\n".join(lines)


def narrate_dedications(status: lq.DedicationStatus) -> str:
    era_names = {
        0: "Ancient",
        1: "Classical",
        2: "Medieval",
        3: "Renaissance",
        4: "Industrial",
        5: "Modern",
        6: "Atomic",
        7: "Information",
    }
    era_name = era_names.get(status.era, f"Era {status.era}")
    cd_str = (
        f" | Next era in: {status.turns_until_next_era} turns"
        if status.turns_until_next_era > 0
        else ""
    )
    lines = [
        f"{status.age_type} Age — {era_name} Era{cd_str}",
        f"Era Score: {status.era_score} (Dark: {status.dark_threshold}, Golden: {status.golden_threshold})",
    ]
    if status.active:
        lines.append(f"\nActive dedications: {', '.join(status.active)}")
    if status.selections_allowed > 0:
        lines.append(f"\n{status.selections_allowed} dedication(s) to choose:")
        for c in status.choices:
            desc = (
                c.golden_desc
                if status.age_type in ("Golden", "Heroic")
                else (c.dark_desc if status.age_type == "Dark" else c.normal_desc)
            )
            lines.append(f"  [{c.index}] {c.name}: {desc}")
        lines.append("\nUse choose_dedication(dedication_index=N) to select.")
    elif not status.active:
        lines.append("\nNo dedications available or required.")
    return "\n".join(lines)


def narrate_district_advisor(
    placements: list[lq.DistrictPlacement], district_type: str
) -> str:
    if not placements:
        return f"No valid placement tiles for {district_type}."
    lines = [f"{district_type} placement options ({len(placements)} tiles):"]
    for i, p in enumerate(placements, 1):
        adj_parts = [f"{v} {k}" for k, v in p.adjacency.items()]
        adj_str = ", ".join(adj_parts) if adj_parts else "no adjacency"
        lines.append(
            f"  #{i} ({p.x},{p.y}) Adj: +{p.total_adjacency} ({adj_str}) — {p.terrain_desc}"
        )
    return "\n".join(lines)


def narrate_wonder_advisor(
    placements: list[lq.WonderPlacement], wonder_name: str
) -> str:
    if not placements:
        return f"No valid placement tiles for {wonder_name} in this city."
    short_name = wonder_name.replace("BUILDING_", "").replace("_", " ").title()
    lines = [f"{wonder_name} placement options ({len(placements)} tiles):"]
    for i, p in enumerate(placements, 1):
        # Build terrain description
        terrain = p.terrain.replace("TERRAIN_", "").replace("_", " ").lower()
        feat = ""
        if p.feature != "none":
            feat = " " + p.feature.replace("FEATURE_", "").replace("_", " ").lower()
        tags = []
        if p.has_river:
            tags.append("river")
        if p.is_coastal:
            tags.append("coastal")
        tag_str = f" [{', '.join(tags)}]" if tags else ""
        warn_parts = []
        if p.improvement != "none":
            imp = p.improvement.replace("IMPROVEMENT_", "").replace("_", " ").lower()
            warn_parts.append(f"⚠ REMOVES {imp}")
        if p.resource != "none":
            res = p.resource.replace("RESOURCE_", "").replace("_", " ").lower()
            warn_parts.append(f"⚠ DISPLACES {res}")
        warn_str = f" — {', '.join(warn_parts)}" if warn_parts else ""
        prefix = "!!" if warn_parts else "  "
        lines.append(
            f"{prefix} #{i} ({p.x},{p.y}) {terrain}{feat}{tag_str}"
            f" — score:{p.displacement_score}{warn_str}"
        )
    best = placements[0]
    lines.append(f"\nRecommended: ({best.x},{best.y}) — lowest displacement")
    lines.append(
        f'Use: set_city_production(city_id=<id>, item_type="BUILDING",'
        f' item_name="{wonder_name}", target_x={best.x}, target_y={best.y})'
    )
    return "\n".join(lines)


def narrate_purchasable_tiles(tiles: list[lq.PurchasableTile]) -> str:
    if not tiles:
        return "No purchasable tiles."
    lines = [f"{len(tiles)} purchasable tiles:"]
    for t in tiles:
        res_str = ""
        if t.resource:
            cls_tag = {"strategic": "*", "luxury": "+", "bonus": ""}.get(
                t.resource_class or "", ""
            )
            res_str = f" [{t.resource}{cls_tag}]"
        lines.append(f"  ({t.x},{t.y}): {t.cost}g — {t.terrain}{res_str}")
    return "\n".join(lines)


def narrate_great_people(gp: list[lq.GreatPersonInfo]) -> str:
    if not gp:
        return "No Great People in timeline."
    lines = [f"{len(gp)} Great People:"]
    for g in gp:
        rate_str = f" (+{g.points_per_turn:.1f}/t)" if g.points_per_turn > 0 else ""
        progress = f"{g.player_points}/{g.cost}{rate_str}"
        recruit_tag = " [CAN RECRUIT]" if g.can_recruit else ""
        entry = f"  {g.class_name}: {g.individual_name} ({g.era_name}) — {g.claimant} — your points: {progress}{recruit_tag}"
        if g.rival_progress:
            entry += f"\n    Rivals: {', '.join(g.rival_progress)}"
        if g.ability:
            entry += f"\n    Ability: {g.ability}"
        # Show patronize costs (skip INT_MAX values which mean unavailable)
        costs = []
        if 0 < g.gold_cost < 2_000_000_000:
            costs.append(f"{g.gold_cost}g")
        if 0 < g.faith_cost < 2_000_000_000:
            costs.append(f"{g.faith_cost}f")
        if costs:
            entry += f"\n    Patronize: {' / '.join(costs)}"
        if g.reject_cost > 0:
            entry += f" | Pass cost: {g.reject_cost} GP pts"
        entry += f"\n    (individual_id: {g.individual_id})"
        lines.append(entry)
    return "\n".join(lines)


def narrate_gp_advisor(result: lq.GPAdvisorResult) -> str:
    district_short = (
        result.target_district.replace("DISTRICT_", "").replace("_", " ").title()
    )
    class_short = (
        result.gp_class.replace("GREAT_PERSON_CLASS_", "").replace("_", " ").title()
    )
    lines = [
        f"Best activation cities for {result.gp_name} ({class_short} -> {district_short}):"
    ]
    if result.charges > 0:
        lines[0] += f" [{result.charges} charge(s)]"
    if not result.cities:
        lines.append("  No cities with a completed matching district found.")
        return "\n".join(lines)
    # Sort: can_activate first, then by city_yield descending
    ranked = sorted(result.cities, key=lambda c: (not c.can_activate, -c.city_yield))
    for i, c in enumerate(ranked, 1):
        status = "CAN ACTIVATE" if c.can_activate else f"needs move (dist {c.distance})"
        yield_str = f", yield {c.city_yield}" if c.city_yield > 0 else ""
        slots_str = ""
        if c.slots_free >= 0:
            slots_str = f", {c.slots_free}/{c.slots_total} great work slots free"
        lines.append(
            f"  {i}. {c.city_name} ({c.district_x},{c.district_y}) — {status}{yield_str}{slots_str}"
        )
    return "\n".join(lines)


def narrate_religion_status(rs: lq.ReligionStatus) -> str:
    if not rs.cities and not rs.summary:
        return "No religion data available."
    lines: list[str] = []
    # Summary — religious victory proximity
    if rs.summary:
        lines.append("Religious Victory Tracker:")
        for s in rs.summary:
            warning = ""
            if s.civs_with_majority >= s.total_majors:
                warning = " !! VICTORY ACHIEVED"
            elif s.civs_with_majority >= s.total_majors - 1:
                warning = " !! IMMINENT"
            lines.append(
                f"  {s.religion_name}: majority in {s.civs_with_majority}/{s.total_majors} civilizations{warning}"
            )
    # Per-civ city breakdown
    if rs.cities:
        by_civ: dict[str, list[lq.CityReligionInfo]] = {}
        for c in rs.cities:
            by_civ.setdefault(c.civ_name, []).append(c)
        lines.append("")
        for civ_name, cities in by_civ.items():
            cs_tag = " [City-State]" if any(c.is_city_state for c in cities) else ""
            lines.append(f"{civ_name}{cs_tag}:")
            for c in cities:
                follower_str = ""
                if c.followers:
                    parts = [f"{name}:{count}" for name, count in c.followers.items()]
                    follower_str = f" ({', '.join(parts)})"
                coord_str = f" at ({c.x},{c.y})" if c.x >= 0 and c.y >= 0 else ""
                press_str = f" [pressure: {c.pressure_per_turn}]" if c.pressure_per_turn else ""
                lines.append(
                    f"  {c.city_name}{coord_str} (pop {c.population}) — {c.majority_religion}{follower_str}{press_str}"
                )
    return "\n".join(lines)


def narrate_trade_routes(status: lq.TradeRouteStatus) -> str:
    lines = [f"Trade Routes: {status.active_count}/{status.capacity} active"]
    on_route = [t for t in status.traders if t.on_route]
    idle = [t for t in status.traders if not t.on_route]
    if on_route:
        lines.append(f"\nOn route ({len(on_route)}):")
        for t in on_route:
            origin = t.route_origin or "?"
            dest = t.route_dest or "?"
            # Owner label
            if t.is_domestic:
                label = "Domestic"
            elif t.is_city_state:
                label = "City-State"
            else:
                label = t.route_owner or "?"
            pos_str = f" at ({t.x},{t.y})" if (t.x > 0 or t.y > 0) else ""
            rem_str = f" [{t.turns_remaining}t left]" if t.turns_remaining >= 0 else ""
            parts = [f"  Trader (id:{t.unit_id}){pos_str} {origin} -> {dest} ({label}){rem_str}"]
            # Yields
            yields = []
            if t.origin_yields:
                yields.append(t.origin_yields)
            if t.dest_yields:
                yields.append(f"-> dest: {t.dest_yields}")
            if yields:
                parts.append(" | " + " ".join(yields))
            # Flags
            flags = []
            if t.has_quest:
                flags.append("[QUEST]")
            if t.has_trading_post:
                flags.append("Trading Post")
            if t.pressure_out > 0 and t.religion_out:
                flags.append(f"{t.religion_out} -> {t.pressure_out}")
            if t.pressure_in > 0 and t.religion_in:
                flags.append(f"{t.religion_in} <- {t.pressure_in}")
            if flags:
                parts.append(" | " + " ".join(flags))
            lines.append("".join(parts))
    if idle:
        lines.append(f"\nIdle ({len(idle)}):")
        for t in idle:
            lines.append(
                f"  Trader (id:{t.unit_id}) at ({t.x},{t.y}) — needs trade_route or teleport"
            )
    if not status.traders:
        lines.append("\nNo trader units.")
    free_slots = status.capacity - status.active_count
    if free_slots > 0:
        lines.append(f"\n{free_slots} free route slot(s) — build/buy a Trader to fill.")
    if status.ghost_count > 0:
        engine_total = status.active_count + status.ghost_count
        lines.append(
            f"\nWARNING: {status.ghost_count} ghost route record(s) in engine "
            f"(engine reports {engine_total}, only {status.active_count} have living traders)."
        )
    return "\n".join(lines)


def narrate_trade_destinations(dests: list[lq.TradeDestination]) -> str:
    if not dests:
        return "No valid trade route destinations. Check that your trader is in a city and has moves."
    domestic = [d for d in dests if d.is_domestic]
    foreign = [d for d in dests if not d.is_domestic]
    lines = [f"{len(dests)} trade route destinations:"]

    def _fmt_dest(d: lq.TradeDestination, show_owner: bool = False) -> str:
        owner = f" ({d.owner_name})" if show_owner and d.owner_name else ""
        parts = [f"  {d.city_name}{owner} at ({d.x},{d.y})"]
        # Yields
        yields = []
        if d.origin_yields:
            yields.append(d.origin_yields)
        if d.dest_yields:
            yields.append(f"-> dest: {d.dest_yields}")
        if yields:
            parts.append(" | " + " ".join(yields))
        # Flags
        flags = []
        if d.has_quest:
            flags.append("[QUEST]")
        if d.has_trading_post:
            flags.append("Trading Post")
        if d.pressure_out > 0 and d.religion_out:
            flags.append(f"{d.religion_out} -> {d.pressure_out}")
        if d.pressure_in > 0 and d.religion_in:
            flags.append(f"{d.religion_in} <- {d.pressure_in}")
        if flags:
            parts.append(" | " + " ".join(flags))
        return "".join(parts)

    if domestic:
        lines.append("\nDomestic (food + production to destination):")
        for d in domestic:
            lines.append(_fmt_dest(d))
    if foreign:
        lines.append("\nInternational (gold to origin):")
        for d in foreign:
            lines.append(_fmt_dest(d, show_owner=True))
    # Summarize city-state quests
    quest_cs = [d.city_name for d in dests if d.has_quest]
    if quest_cs:
        lines.append(
            f"\nCity-state quests (send trade route for envoy): {', '.join(quest_cs)}"
        )
    lines.append("\nUse unit_action with action='trade_route', target_x=X, target_y=Y")
    return "\n".join(lines)


def narrate_world_congress(status: lq.WorldCongressStatus) -> str:
    lines = []
    imminent = not status.is_in_session and status.turns_until_next <= 0

    if status.is_in_session or imminent:
        if status.is_in_session:
            lines.append("World Congress: IN SESSION (vote required!)")
        else:
            lines.append(
                "World Congress: FIRES THIS TURN — use queue_wc_votes() before end_turn()!"
            )
        # Build clear cost table: "N votes = X favor total"
        costs = status.favor_costs
        if costs and len(costs) > 1:
            cost_entries = []
            for i, c in enumerate(costs):
                n = i + 1  # 1-indexed vote count
                if n == 1:
                    cost_entries.append("1 vote=free")
                else:
                    cost_entries.append(f"{n}={c}")
                if c > status.favor:
                    break  # stop showing costs we can't afford
            costs_str = ", ".join(cost_entries)
        else:
            costs_str = "1 vote=free, 2=10, 3=30, 4=60, 5=100, 6=150, 7=210, 8=280, 9=360, 10=450, 11=550"
        lines.append(f"Favor: {status.favor} | Vote costs (cumulative): {costs_str}")
    else:
        if status.turns_until_next >= 0:
            lines.append(
                f"World Congress: Next session in {status.turns_until_next} turns"
            )
        else:
            lines.append("World Congress: Not yet convened")
        lines.append(f"Favor: {status.favor}")

    if status.resolutions:
        lines.append("")
        for i, r in enumerate(status.resolutions, 1):
            if status.is_in_session:
                # Active session — show full voting details
                lines.append(f"Resolution #{i}: {r.name} (hash: {r.resolution_hash})")
                lines.append(f"  Target type: {r.target_kind}")
                if r.effect_a:
                    lines.append(f"  Option A: {r.effect_a}")
                if r.effect_b:
                    lines.append(f"  Option B: {r.effect_b}")
                if r.possible_targets:
                    tgt_strs = []
                    for t in r.possible_targets:
                        if ":" in t:
                            tid, tname = t.split(":", 1)
                            tgt_strs.append(f"[target={tid}] {tname}")
                        else:
                            tgt_strs.append(t)
                    lines.append(f"  Targets: {', '.join(tgt_strs)}")
                lines.append(
                    f'  -> queue_wc_votes(votes=\'[{{"hash": {r.resolution_hash}, "option": 1or2, "target": 0, "votes": 1}}]\')'
                )
            elif imminent:
                # Imminent but not yet in session — resolutions are LAST SESSION's passed outcomes
                # Show as active effects, not as upcoming votes
                outcome = "A" if r.winner == 0 else "B" if r.winner == 1 else "?"
                effect = (
                    r.effect_a if r.winner == 0 else r.effect_b if r.winner == 1 else ""
                )
                chosen = f" ({r.chosen_thing})" if r.chosen_thing else ""
                lines.append(f"  {r.name} — Outcome {outcome}{chosen}: {effect}")
            else:
                outcome = "A" if r.winner == 0 else "B" if r.winner == 1 else "?"
                effect = (
                    r.effect_a if r.winner == 0 else r.effect_b if r.winner == 1 else ""
                )
                chosen = f" ({r.chosen_thing})" if r.chosen_thing else ""
                lines.append(f"  {r.name} — Outcome {outcome}{chosen}: {effect}")

        if imminent:
            lines.append("")
            lines.append(
                "NOTE: Above are ACTIVE EFFECTS from last session. Upcoming resolutions will be different."
            )
            lines.append(
                "The handler resolves targets at runtime during the WC session."
            )
            lines.append("")
            lines.append(
                'To vote: queue_wc_votes(votes=\'[{"hash": <hash>, "option": 1or2, "target": <player_id>, "votes": N}, ...]\')'
            )
            lines.append(
                "Common hashes: Diplomatic Victory = 334823573. Use get_diplomacy for player IDs."
            )
            lines.append("Then call end_turn() — handler fires during WC processing.")

    if status.proposals:
        lines.append("\nProposals:")
        for p in status.proposals:
            lines.append(f"  {p.sender_name} -> {p.target_name}: {p.description}")

    if status.emergencies:
        lines.append("\nActive Emergencies / Competitions:")
        for e in status.emergencies:
            lines.append(f"  {e}")

    return "\n".join(lines)


def narrate_victory_progress(vp: lq.VictoryProgress) -> str:
    if not vp.players:
        return "No victory data available."

    lines = ["=== VICTORY PROGRESS ==="]

    # Which victory types are enabled? Empty set = all (backwards compat).
    ev = vp.enabled_victories
    all_enabled = not ev  # empty = legacy / all enabled

    if not all_enabled:
        enabled_names = []
        vname_map = {
            "VICTORY_TECHNOLOGY": "Science",
            "VICTORY_CONQUEST": "Domination",
            "VICTORY_CULTURE": "Culture",
            "VICTORY_RELIGIOUS": "Religious",
            "VICTORY_DIPLOMATIC": "Diplomatic",
        }
        for vt in [
            "VICTORY_TECHNOLOGY",
            "VICTORY_CONQUEST",
            "VICTORY_CULTURE",
            "VICTORY_RELIGIOUS",
            "VICTORY_DIPLOMATIC",
        ]:
            if vt in ev:
                enabled_names.append(vname_map[vt])
        disabled = [v for k, v in vname_map.items() if k not in ev]
        lines.append(f"\nEnabled: {', '.join(enabled_names)}")
        if disabled:
            lines.append(f"Disabled: {', '.join(disabled)}")
    lines.append("")

    # Find our player (prefer explicit is_local flag, fallback to first met player)
    us = next((p for p in vp.players if p.is_local), None) or next(
        (p for p in vp.players if p.is_met and not p.name.startswith("Unmet")), None
    )
    met_players = [p for p in vp.players if p.is_met]
    total_majors = len(vp.players)

    # --- Science Victory ---
    if all_enabled or "VICTORY_TECHNOLOGY" in ev:
        lines.append("SCIENCE VICTORY (complete 4 space milestones + reach exoplanet light-years)")
        sci_sorted = sorted(
            vp.players,
            key=lambda p: (p.science_vp, p.space_projects_done, p.techs_researched),
            reverse=True,
        )
        for rank, p in enumerate(sci_sorted, 1):
            marker = " <--" if us and p.player_id == us.player_id else ""
            ly_rate = f" (+{p.science_vp_per_turn} ly/t)" if p.science_vp_per_turn > 0 else ""
            sp_info = (
                f" | {p.spaceports} spaceport(s)" if (us and p.player_id == us.player_id and p.spaceports > 0) else ""
            )
            ms_info = f" | {p.space_projects_done}/4 milestones" if p.space_projects_done > 0 else ""
            lines.append(
                f"  #{rank} {p.name}: {p.science_vp}/{p.science_vp_needed} ly{ly_rate}{ms_info} | {p.techs_researched} techs{sp_info}{marker}"
            )

        if vp.space_projects:
            lines.append("")
            lines.append("  YOUR SPACE PROJECT CHAIN:")
            for sp in vp.space_projects:
                icons = {
                    "completed": "[DONE]",
                    "building": "[>>>]",
                    "ready": "[READY]",
                    "unlocked": "[UNLOCKED]",
                    "available": "[READY]",  # legacy compat
                    "locked": "[LOCKED]",
                }
                icon = icons.get(sp.status, sp.status.upper())
                detail = f"    {icon} {sp.name}"
                if sp.status == "building":
                    detail += f" -- {sp.progress_pct}% ({sp.turns_remaining} turns) in {sp.city_name}"
                if sp.status == "unlocked":
                    detail += " -- tech done, need Spaceport or prior space project"
                if sp.status == "locked":
                    tech_status = "HAVE" if sp.has_tech else "NEED"
                    tech_name = (
                        sp.tech_prereq.replace("TECH_", "").replace("_", " ").title()
                    )
                    detail += f" -- requires {tech_name} ({tech_status})"
                if sp.cost > 0 and sp.status != "completed":
                    detail += f" [cost: {sp.cost}]"
                lines.append(detail)

    # --- Domination Victory ---
    if all_enabled or "VICTORY_CONQUEST" in ev:
        lines.append("")
        lines.append(f"DOMINATION (control all {total_majors} original capitals)")
        dom_sorted = sorted(
            vp.players,
            key=lambda p: (p.original_capitals_held, p.military_strength),
            reverse=True,
        )
        for rank, p in enumerate(dom_sorted, 1):
            holds = vp.capitals_held.get(p.name, True)
            status = "holds own capital" if holds else "CAPITAL LOST"
            mil_str = f" | military {p.military_strength}" if p.is_met else ""
            marker = " <--" if us and p.player_id == us.player_id else ""
            lines.append(
                f"  #{rank} {p.name}: {p.original_capitals_held}/{total_majors} original capitals ({status}){mil_str}{marker}"
            )

    # --- Culture Victory ---
    if all_enabled or "VICTORY_CULTURE" in ev:
        lines.append("")
        lines.append("CULTURE (your TOTAL foreign tourists > every rival's domestic tourists)")
        rivals = [p for p in vp.players if not (us and p.player_id == us.player_id)]
        highest_rival_dom = max((p.staycationers for p in rivals), default=0)
        if us:
            needed = highest_rival_dom + 1 if rivals else 1
            lines.append(
                f"  Our progress: {us.foreign_tourists}/{needed} foreign tourists (tourism: {us.tourism}/t, our domestic: {us.staycationers})"
            )
        cul_sorted = sorted(
            vp.players,
            key=lambda p: (p.foreign_tourists, p.tourism, p.staycationers),
            reverse=True,
        )
        for rank, p in enumerate(cul_sorted, 1):
            marker = " <--" if us and p.player_id == us.player_id else ""
            from_them = (
                f" | visiting us from them: {vp.our_tourists_from.get(p.name, 0)}"
                if (p.is_met and not (us and p.player_id == us.player_id))
                else ""
            )
            lines.append(
                f"  #{rank} {p.name}: {p.foreign_tourists} foreign | {p.staycationers} domestic | {p.tourism} tourism/t{from_them}{marker}"
            )

    # --- Religious Victory ---
    if all_enabled or "VICTORY_RELIGIOUS" in ev:
        lines.append("")
        slots_str = (
            f" — slots: {vp.religions_founded}/{vp.religions_max}"
            if vp.religions_max > 0
            else ""
        )
        lines.append(f"RELIGION (your religion majority in all {total_majors} civs{slots_str})")
        for p in vp.players:
            rel = vp.religion_majority.get(p.name, "none")
            rel_short = (
                rel.replace("RELIGION_", "").title() if rel != "none" else "none"
            )
            founded_name = vp.religion_founded_names.get(p.name)
            founded = f" (FOUNDED: {founded_name})" if founded_name else ""
            marker = " <--" if us and p.player_id == us.player_id else ""
            lines.append(
                f"  {p.name}: majority={rel_short}{founded} | {p.religion_cities} cities converted{marker}"
            )
        if vp.religions_max > 0 and vp.religions_founded >= vp.religions_max:
            lines.append(
                f"  !! All {vp.religions_max} religion slots filled — no more Great Prophets available"
            )

    # --- Diplomatic Victory ---
    if all_enabled or "VICTORY_DIPLOMATIC" in ev:
        lines.append("")
        lines.append("DIPLOMATIC (20 VP from World Congress)")
        diplo_sorted = sorted(vp.players, key=lambda p: p.diplomatic_vp, reverse=True)
        for rank, p in enumerate(diplo_sorted, 1):
            marker = " <--" if us and p.player_id == us.player_id else ""
            lines.append(f"  #{rank} {p.name}: {p.diplomatic_vp}/20 VP{marker}")

    # --- Score Victory (always shown as fallback context) ---
    lines.append("")
    lines.append("SCORE (World Rankings overall)")
    score_sorted = sorted(vp.players, key=lambda p: p.score, reverse=True)
    for rank, p in enumerate(score_sorted, 1):
        marker = " <--" if us and p.player_id == us.player_id else ""
        lines.append(f"  #{rank} {p.name}: {p.score}{marker}")

    # --- HUD Ribbon Intelligence (met civs only — exact 1:1 with in-game HUD Ribbon) ---
    lines.append("")
    if len(met_players) <= 1:
        lines.append("HUD RIBBON (no rival civilizations met yet)")
    else:
        lines.append(f"HUD RIBBON (met civilizations: {len(met_players)}/{total_majors})")
        for p in sorted(met_players, key=lambda p: p.score, reverse=True):
            marker = " <--" if us and p.player_id == us.player_id else ""
            city_lbl = (
                f"{p.num_cities} cities"
                if (us and p.player_id == us.player_id)
                else f"{p.num_cities} revealed cities"
            )
            lines.append(
                f"  {p.name}: Score {p.score} | Sci {p.science_yield:.1f} Cul {p.culture_yield:.1f} | "
                f"Mil {p.military_strength} | Gold {p.gold_balance:.0f} ({p.gold_yield:+.0f}/t) | "
                f"Faith {p.faith_balance:.0f} | Favor {p.diplomatic_favor} | {city_lbl}{marker}"
            )

    # --- Victory Path Assessment ---
    if us:
        lines.append("")
        lines.append("VICTORY ASSESSMENT")
        assessments: list[tuple[str, int, str]] = []  # (type, viability 0-100, reason)

        # Science: assess by tech count relative to World Rankings leader and science VP progress
        if all_enabled or "VICTORY_TECHNOLOGY" in ev:
            sci_leader = max(vp.players, key=lambda p: p.techs_researched)
            sci_gap = sci_leader.techs_researched - us.techs_researched
            best_label = (
                f"leader: {sci_leader.name} ({sci_leader.techs_researched})"
            )
            if us.science_vp > 0:
                assessments.append(
                    (
                        "Science",
                        80,
                        f"Exoplanet launched ({us.science_vp}/{us.science_vp_needed} ly)",
                    )
                )
            elif sci_gap <= 0:
                assessments.append(
                    (
                        "Science",
                        70,
                        f"Tech leader ({us.techs_researched} techs)",
                    )
                )
            elif sci_gap <= 5:
                assessments.append(
                    ("Science", 60, f"Near tech lead ({sci_gap} behind {best_label})")
                )
            elif sci_gap <= 15:
                assessments.append(
                    ("Science", 30, f"Behind in tech ({sci_gap} behind {best_label})")
                )
            else:
                assessments.append(
                    (
                        "Science",
                        10,
                        f"Far behind in tech ({sci_gap} behind {best_label})",
                    )
                )

        # Domination: check our military vs met civs only
        if all_enabled or "VICTORY_CONQUEST" in ev:
            our_holds = vp.capitals_held.get(us.name, True)
            best_mil = max((p.military_strength for p in met_players), default=us.military_strength)
            if not our_holds:
                assessments.append(
                    ("Domination", 5, "CAPITAL LOST — defensive priority!")
                )
            elif len(met_players) <= 1:
                assessments.append(
                    (
                        "Domination",
                        20,
                        f"No rivals met yet (our military {us.military_strength})",
                    )
                )
            elif us.military_strength >= best_mil * 0.8:
                rivals_remaining = total_majors - us.original_capitals_held
                assessments.append(
                    (
                        "Domination",
                        40,
                        f"Strong military ({us.military_strength} vs met best {best_mil}), {rivals_remaining} rival capitals remaining",
                    )
                )
            else:
                assessments.append(
                    (
                        "Domination",
                        15,
                        f"Military weaker than met leader ({us.military_strength} vs {best_mil})",
                    )
                )

        # Culture: compare our TOTAL foreign tourists vs highest rival domestic tourists
        if all_enabled or "VICTORY_CULTURE" in ev:
            rivals = [p for p in vp.players if p.player_id != us.player_id]
            if rivals:
                max_dom = max(p.staycationers for p in rivals)
                max_gap = max_dom + 1 - us.foreign_tourists
                if max_gap <= 0:
                    assessments.append(
                        ("Culture", 95, "CULTURALLY DOMINANT over all civs!")
                    )
                elif max_gap <= 10:
                    assessments.append(
                        (
                            "Culture",
                            70,
                            f"Close to cultural victory (max gap: {max_gap})",
                        )
                    )
                elif max_gap <= 30:
                    assessments.append(
                        ("Culture", 40, f"Tourism growing (max gap: {max_gap})")
                    )
                else:
                    assessments.append(
                        ("Culture", 15, f"Large tourism gap (max gap: {max_gap})")
                    )
            else:
                assessments.append(("Culture", 20, "No tourism data"))

        # Religion: check if we founded one
        if all_enabled or "VICTORY_RELIGIOUS" in ev:
            if us.has_religion:
                total_civs = len([p for p in vp.players if p.name != "Unmet"])
                our_rel = vp.religion_majority.get(us.name, "none")
                converted = sum(
                    1 for rel in vp.religion_majority.values() if rel == our_rel
                )
                assessments.append(
                    (
                        "Religion",
                        min(70, converted * 100 // total_civs),
                        f"Religion in {converted}/{total_civs} civs",
                    )
                )
            else:
                assessments.append(("Religion", 0, "No founded religion — path closed"))

        # Diplomatic: steady accumulation
        if all_enabled or "VICTORY_DIPLOMATIC" in ev:
            if us.diplomatic_vp >= 15:
                assessments.append(
                    ("Diplomatic", 80, f"{us.diplomatic_vp}/20 VP — close!")
                )
            elif us.diplomatic_vp >= 8:
                assessments.append(
                    ("Diplomatic", 50, f"{us.diplomatic_vp}/20 VP — mid-game")
                )
            else:
                assessments.append(
                    ("Diplomatic", 20, f"{us.diplomatic_vp}/20 VP — slow accumulation")
                )

        # Score: always a fallback — met civilizations only
        pop_demo = vp.demographics.get("Population")
        if len(vp.players) <= 1:
            assessments.append(("Score", 25, "No rivals met yet — rankings unavailable"))
        elif pop_demo:
            assessments.append(
                (
                    "Score",
                    50 if pop_demo.rank <= 2 else 25,
                    f"Rank #{pop_demo.rank} by met-civ population (proxy for score)",
                )
            )
        else:
            our_rank = sorted(vp.players, key=lambda p: p.score, reverse=True)
            our_pos = (
                next(
                    (i for i, p in enumerate(our_rank) if p.player_id == us.player_id),
                    0,
                )
                + 1
            )
            assessments.append(
                (
                    "Score",
                    50 if our_pos <= 2 else 25,
                    f"Rank #{our_pos} by score (met civs only)",
                )
            )

        # Sort by viability and display
        assessments.sort(key=lambda a: a[1], reverse=True)
        best = assessments[0]
        for vtype, viability, reason in assessments:
            bar = "#" * (viability // 10) + "-" * (10 - viability // 10)
            rec = " ** RECOMMENDED **" if vtype == best[0] and viability >= 30 else ""
            lines.append(f"  {vtype:12s} [{bar}] {viability}% — {reason}{rec}")

    return "\n".join(lines)


def narrate_notifications(notifs: list[lq.GameNotification]) -> str:
    if not notifs:
        return "No active notifications."

    action_required = [n for n in notifs if n.is_action_required]
    info_notifs = [n for n in notifs if not n.is_action_required]

    lines = []
    if action_required:
        lines.append(f"== Action Required ({len(action_required)}) ==")
        for n in action_required:
            hint = f"  -> Use: {n.resolution_hint}" if n.resolution_hint else ""
            loc = f" at ({n.x},{n.y})" if n.x >= 0 else ""
            lines.append(f"  * {n.message}{loc}{hint}")

    if info_notifs:
        if lines:
            lines.append("")
        lines.append(f"== Notifications ({len(info_notifs)}) ==")
        for n in info_notifs:
            hint = f"  -> {n.resolution_hint}" if n.resolution_hint else ""
            loc = f" at ({n.x},{n.y})" if n.x >= 0 else ""
            lines.append(f"  - {n.message}{loc}{hint}")

    return "\n".join(lines)


def narrate_move_discoveries(
    newly_revealed: list[tuple[int, int, dict]],
    total_new: int,
) -> str:
    """Narrate newly revealed tiles after a unit move.

    *newly_revealed* is a list of ``(x, y, metadata)`` for each tile that
    the engine had never revealed to this player before this move.
    *total_new* is the full count (may exceed len(newly_revealed) if some
    tiles lacked metadata).

    Returns empty string when nothing new was revealed.
    """
    if total_new == 0:
        return ""

    # Classify tiles as "notable" (resource, enemy unit, camp, city, river+hills)
    notable: list[str] = []
    for x, y, m in newly_revealed:
        parts: list[str] = []
        terrain = m.get("terrain", "").replace("TERRAIN_", "").replace("_", " ").title()
        if m.get("hills"):
            terrain += " Hills"
        parts.append(terrain)
        if m.get("feature"):
            feat = m["feature"].replace("FEATURE_", "").replace("_", " ").title()
            parts.append(feat)
        is_notable = False
        if m.get("resource"):
            res = m["resource"].replace("RESOURCE_", "").replace("_", " ").title()
            cls = m.get("resource_class", "")
            marker = "*" if cls == "strategic" else "+" if cls == "luxury" else ""
            parts.append(f"[{res}{marker}]")
            is_notable = True
        if m.get("units"):
            for u in m["units"]:
                parts.append(f"**[{u}]**")
            is_notable = True
        if m.get("camp"):
            parts.append("**[Barbarian Camp!]**")
            is_notable = True
        if m.get("city"):
            parts.append(f"**[City: {m['city']}]**")
            is_notable = True
        if is_notable:
            notable.append(f"  ({x},{y}): {' '.join(parts)}")

    n_notable = len(notable)
    n_mundane = total_new - n_notable
    lines: list[str] = []
    if n_notable:
        lines.append(f"Revealed {total_new} new tiles ({n_notable} notable):")
        lines.extend(notable)
        if n_mundane > 0:
            lines.append(f"  + {n_mundane} mundane tiles")
    else:
        lines.append(f"Revealed {total_new} new tiles (no notable features)")
    return "\n".join(lines)
