"""Tech domain — Lua builders and parsers."""

from __future__ import annotations

from civ_mcp.lua._helpers import _LUA_PLAYER_TRAITS, SENTINEL, _bail
from civ_mcp.lua.models import (
    CivicOption,
    LockedCivic,
    LockedTech,
    TechCivicStatus,
    TechOption,
)


def build_tech_civics_query() -> str:
    return """
local id = Game.GetLocalPlayer()
local te = Players[id]:GetTechs()
local cu = Players[id]:GetCulture()
{PLAYER_TRAITS}
local function traitAllowed(row)
    return not row.TraitType or myTraits[row.TraitType] == true
end
local function cleanStr(s)
    if not s then return "" end
    local out = tostring(s):gsub("|", "/"):gsub("[\\r\\n]+", " ")
    return out
end
local techIdx = te:GetResearchingTech()
local civicIdx = cu:GetProgressingCivic()
local techName = "None"
local techTurns = -1
if techIdx >= 0 then
    techName = cleanStr(Locale.Lookup(GameInfo.Technologies[techIdx].Name))
    techTurns = te:GetTurnsToResearch(techIdx)
end
local civicName = "None"
local civicTurns = -1
if civicIdx >= 0 then
    civicName = cleanStr(Locale.Lookup(GameInfo.Civics[civicIdx].Name))
    civicTurns = cu:GetTurnsLeftOnCurrentCivic()
end
print("CURRENT|" .. techName .. "|" .. techTurns .. "|" .. civicName .. "|" .. civicTurns)

-- Pre-build unlock lookup maps for techs & civics (filtered by our civ/leader traits)
local techUnlocks = {}
local civicUnlocks = {}
local function addUnlock(tbl, key, label)
    if not key or key == "" then return end
    if not tbl[key] then tbl[key] = {} end
    table.insert(tbl[key], label)
end
for u in GameInfo.Units() do
    if traitAllowed(u) then
        local nm = cleanStr(Locale.Lookup(u.Name))
        if u.PrereqTech then addUnlock(techUnlocks, u.PrereqTech, nm) end
        if u.PrereqCivic then addUnlock(civicUnlocks, u.PrereqCivic, nm) end
    end
end
for bld in GameInfo.Buildings() do
    if traitAllowed(bld) then
        local nm = cleanStr(Locale.Lookup(bld.Name))
        if bld.IsWonder then nm = "Wonder: " .. nm end
        if bld.PrereqTech then addUnlock(techUnlocks, bld.PrereqTech, nm) end
        if bld.PrereqCivic then addUnlock(civicUnlocks, bld.PrereqCivic, nm) end
    end
end
for d in GameInfo.Districts() do
    if traitAllowed(d) then
        local nm = cleanStr(Locale.Lookup(d.Name))
        if d.PrereqTech then addUnlock(techUnlocks, d.PrereqTech, nm) end
        if d.PrereqCivic then addUnlock(civicUnlocks, d.PrereqCivic, nm) end
    end
end
for imp in GameInfo.Improvements() do
    if traitAllowed(imp) then
        local nm = cleanStr(Locale.Lookup(imp.Name))
        if imp.PrereqTech then addUnlock(techUnlocks, imp.PrereqTech, nm) end
        if imp.PrereqCivic then addUnlock(civicUnlocks, imp.PrereqCivic, nm) end
    end
end
for r in GameInfo.Resources() do
    if r.PrereqTech then addUnlock(techUnlocks, r.PrereqTech, "Reveals " .. cleanStr(Locale.Lookup(r.Name))) end
    if r.PrereqCivic then addUnlock(civicUnlocks, r.PrereqCivic, "Reveals " .. cleanStr(Locale.Lookup(r.Name))) end
end
pcall(function()
    for proj in GameInfo.Projects() do
        local nm = "Project: " .. cleanStr(Locale.Lookup(proj.Name))
        if proj.PrereqTech then addUnlock(techUnlocks, proj.PrereqTech, nm) end
        if proj.PrereqCivic then addUnlock(civicUnlocks, proj.PrereqCivic, nm) end
    end
end)
pcall(function()
    for feat in GameInfo.Features() do
        if feat.RemoveTech then
            addUnlock(techUnlocks, feat.RemoveTech, "Harvest/Remove " .. cleanStr(Locale.Lookup(feat.Name)))
        end
    end
end)
pcall(function()
    local yShort = {YIELD_FOOD="Food", YIELD_PRODUCTION="Prod", YIELD_GOLD="Gold", YIELD_SCIENCE="Sci", YIELD_CULTURE="Cul", YIELD_FAITH="Faith"}
    for row in GameInfo.Improvement_BonusYieldChanges() do
        local impRow = GameInfo.Improvements[row.ImprovementType]
        if impRow and traitAllowed(impRow) and (row.BonusYieldChange or 0) ~= 0 then
            local impName = cleanStr(Locale.Lookup(impRow.Name))
            local yn = yShort[row.YieldType] or row.YieldType
            local lbl = impName .. " +" .. row.BonusYieldChange .. " " .. yn
            if row.PrereqTech then addUnlock(techUnlocks, row.PrereqTech, lbl) end
            if row.PrereqCivic then addUnlock(civicUnlocks, row.PrereqCivic, lbl) end
        end
    end
end)
-- Embark / Ocean navigation unlocks
for tech in GameInfo.Technologies() do
    if tech.EmbarkAll then addUnlock(techUnlocks, tech.TechnologyType, "Units can embark") end
    if tech.EmbarkUnitType then
        local uRow = GameInfo.Units[tech.EmbarkUnitType]
        if uRow then addUnlock(techUnlocks, tech.TechnologyType, cleanStr(Locale.Lookup(uRow.Name)) .. " can embark") end
    end
end
pcall(function()
    for row in GameInfo.TechnologyModifiers() do
        if row.ModifierId and row.ModifierId:find("OCEAN") then
            addUnlock(techUnlocks, row.TechnologyType, "Ocean navigation")
        end
    end
end)
-- Civic-specific unlocks: Policies (with short effects), Governments, Envoys, Governor Titles, Diplomatic Actions
pcall(function()
    for pol in GameInfo.Policies() do
        if pol.PrereqCivic then
            local pName = cleanStr(Locale.Lookup(pol.Name))
            local pSlot = (pol.GovernmentSlotType or ""):gsub("SLOT_", "")
            local pDesc = cleanStr(Locale.Lookup(pol.Description))
            if #pDesc > 90 then pDesc = pDesc:sub(1, 87) .. "..." end
            addUnlock(civicUnlocks, pol.PrereqCivic, "Policy[" .. pSlot .. "]: " .. pName .. " (" .. pDesc .. ")")
        end
    end
end)
pcall(function()
    for gov in GameInfo.Governments() do
        if gov.PrereqCivic then
            addUnlock(civicUnlocks, gov.PrereqCivic, "Gov: " .. cleanStr(Locale.Lookup(gov.Name)))
        end
    end
end)
pcall(function()
    local modArgs = {}
    for arg in GameInfo.ModifierArguments() do
        if arg.Name == "Amount" then modArgs[arg.ModifierId] = tonumber(arg.Value) or 1 end
    end
    for cm in GameInfo.CivicModifiers() do
        local mod = GameInfo.Modifiers[cm.ModifierId]
        if mod and mod.ModifierType then
            local amt = modArgs[cm.ModifierId] or 1
            if mod.ModifierType:find("INFLUENCE_TOKEN") then
                addUnlock(civicUnlocks, cm.CivicType, "+" .. amt .. " Envoy")
            elseif mod.ModifierType:find("GOVERNOR_POINTS") then
                addUnlock(civicUnlocks, cm.CivicType, "+" .. amt .. " Governor Title")
            elseif mod.ModifierType:find("TRADE_ROUTE_CAPACITY") then
                addUnlock(civicUnlocks, cm.CivicType, "+" .. amt .. " Trade Route")
            elseif mod.ModifierType:find("SPY_CAPACITY") then
                addUnlock(civicUnlocks, cm.CivicType, "+" .. amt .. " Spy Capacity")
            elseif mod.ModifierType:find("CORPS") then
                addUnlock(civicUnlocks, cm.CivicType, "Form Corps/Fleets")
            elseif mod.ModifierType:find("ARMIES") or mod.ModifierType:find("ARMY") then
                addUnlock(civicUnlocks, cm.CivicType, "Form Armies/Armadas")
            end
        end
    end
end)
pcall(function()
    for da in GameInfo.DiplomaticActions() do
        if da.InitiatorPrereqCivic and da.Name then
            addUnlock(civicUnlocks, da.InitiatorPrereqCivic, "Diplo: " .. cleanStr(Locale.Lookup(da.Name)))
        end
    end
end)

-- Build boost lookup
local boostsByTech = {}
local boostsByCivic = {}
for b in GameInfo.Boosts() do
    if b.TechnologyType then boostsByTech[b.TechnologyType] = b end
    if b.CivicType then boostsByCivic[b.CivicType] = b end
end
-- Build tech prereqs lookup
local techPrereqs = {}
pcall(function()
    for row in GameInfo.TechnologyPrereqs() do
        if not techPrereqs[row.Technology] then techPrereqs[row.Technology] = {} end
        table.insert(techPrereqs[row.Technology], row.PrereqTech)
    end
end)
for tech in GameInfo.Technologies() do
    if te:CanResearch(tech.Index) and not te:HasTech(tech.Index) then
        local cost = te:GetResearchCost(tech.Index)
        local progress = te:GetResearchProgress(tech.Index)
        local turns = te:GetTurnsToResearch(tech.Index)
        local pct = cost > 0 and math.floor(progress * 100 / cost) or 0
        local boosted = te:HasBoostBeenTriggered(tech.Index)
        local boostDesc = ""
        local boostPct = 40
        local b = boostsByTech[tech.TechnologyType]
        if b then
            boostPct = b.Boost or 40
            if b.TriggerDescription then boostDesc = cleanStr(Locale.Lookup(b.TriggerDescription)) end
        end
        local unlockStr = techUnlocks[tech.TechnologyType] and table.concat(techUnlocks[tech.TechnologyType], "; ") or ""
        local boostTag = boosted and "BOOSTED" or "UNBOOSTED"
        local prereqStr = techPrereqs[tech.TechnologyType] and table.concat(techPrereqs[tech.TechnologyType], ",") or ""
        print("TECH|" .. cleanStr(Locale.Lookup(tech.Name)) .. "|" .. tech.TechnologyType .. "|" .. cost .. "|" .. pct .. "|" .. turns .. "|" .. boostTag .. "|" .. boostDesc .. "|" .. unlockStr .. "|" .. prereqStr .. "|" .. (tech.EraType or "") .. "|" .. boostPct)
    end
end
local completedTechList = {}
for tech in GameInfo.Technologies() do
    if te:HasTech(tech.Index) then table.insert(completedTechList, cleanStr(Locale.Lookup(tech.Name))) end
end
local completedCivicList = {}
for civic in GameInfo.Civics() do
    if cu:HasCivic(civic.Index) then table.insert(completedCivicList, cleanStr(Locale.Lookup(civic.Name))) end
end
print("COMPLETED|" .. #completedTechList .. "|" .. #completedCivicList)
if #completedTechList > 0 then print("COMPLETED_TECHS|" .. table.concat(completedTechList, ", ")) end
if #completedCivicList > 0 then print("COMPLETED_CIVICS|" .. table.concat(completedCivicList, ", ")) end

local prereqs = {}
for row in GameInfo.CivicPrereqs() do
    if not prereqs[row.Civic] then prereqs[row.Civic] = {} end
    table.insert(prereqs[row.Civic], row.PrereqCivic)
end
local cultureYield = cu:GetCultureYield() or 0
for civic in GameInfo.Civics() do
    if not cu:HasCivic(civic.Index) then
        local canProgress = true
        if prereqs[civic.CivicType] then
            for _, pType in ipairs(prereqs[civic.CivicType]) do
                local pEntry = GameInfo.Civics[pType]
                if pEntry and not cu:HasCivic(pEntry.Index) then canProgress = false; break end
            end
        end
        if canProgress then
            local cost = cu:GetCultureCost(civic.Index)
            local currentProg = 0
            pcall(function() currentProg = cu:GetCulturalProgress(civic.Index) end)
            local pct2 = cost > 0 and math.floor(currentProg * 100 / cost) or 0
            local turns2 = -1
            if civic.Index == civicIdx then
                turns2 = cu:GetTurnsLeftOnCurrentCivic()
            elseif cultureYield > 0 then
                local remaining = math.max(0, cost - currentProg)
                turns2 = math.max(1, math.ceil(remaining / cultureYield))
            end
            local boosted2 = cu:HasBoostBeenTriggered(civic.Index)
            local boostDesc2 = ""
            local boostPct2 = 40
            local b2 = boostsByCivic[civic.CivicType]
            if b2 then
                boostPct2 = b2.Boost or 40
                if b2.TriggerDescription then boostDesc2 = cleanStr(Locale.Lookup(b2.TriggerDescription)) end
            end
            local boostTag2 = boosted2 and "BOOSTED" or "UNBOOSTED"
            local civicPrereqStr = prereqs[civic.CivicType] and table.concat(prereqs[civic.CivicType], ",") or ""
            local cUnlockStr = civicUnlocks[civic.CivicType] and table.concat(civicUnlocks[civic.CivicType], "; ") or ""
            print("CIVIC|" .. cleanStr(Locale.Lookup(civic.Name)) .. "|" .. civic.CivicType .. "|" .. cost .. "|" .. pct2 .. "|" .. turns2 .. "|" .. boostTag2 .. "|" .. boostDesc2 .. "|" .. civicPrereqStr .. "|" .. (civic.EraType or "") .. "|" .. cUnlockStr .. "|" .. boostPct2)
        end
    end
end
-- Locked civics: full tree (no curEra+2 truncation) with cost & unlocks
for civic in GameInfo.Civics() do
    if not cu:HasCivic(civic.Index) then
        local missing = {}
        if prereqs[civic.CivicType] then
            for _, pType in ipairs(prereqs[civic.CivicType]) do
                local pEntry = GameInfo.Civics[pType]
                if pEntry and not cu:HasCivic(pEntry.Index) then
                    table.insert(missing, cleanStr(Locale.Lookup(pEntry.Name)))
                end
            end
        end
        if #missing > 0 then
            local cost = cu:GetCultureCost(civic.Index)
            local boostDesc = ""
            local b = boostsByCivic[civic.CivicType]
            if b and b.TriggerDescription then boostDesc = cleanStr(Locale.Lookup(b.TriggerDescription)) end
            local boostTag = cu:HasBoostBeenTriggered(civic.Index) and "BOOSTED" or "UNBOOSTED"
            local cUnlockStr = civicUnlocks[civic.CivicType] and table.concat(civicUnlocks[civic.CivicType], "; ") or ""
            print("LOCKED_CIVIC|" .. cleanStr(Locale.Lookup(civic.Name)) .. "|" .. civic.CivicType .. "|" .. table.concat(missing, ",") .. "|" .. (civic.EraType or "") .. "|" .. boostTag .. "|" .. boostDesc .. "|" .. cost .. "|" .. cUnlockStr)
        end
    end
end
-- Locked techs: full tree (no curEra+2 truncation) with cost & unlocks
for tech in GameInfo.Technologies() do
    if not te:HasTech(tech.Index) and not te:CanResearch(tech.Index) then
        local missing = {}
        if techPrereqs[tech.TechnologyType] then
            for _, pType in ipairs(techPrereqs[tech.TechnologyType]) do
                local pEntry = GameInfo.Technologies[pType]
                if pEntry and not te:HasTech(pEntry.Index) then
                    table.insert(missing, cleanStr(Locale.Lookup(pEntry.Name)))
                end
            end
        end
        if #missing > 0 then
            local cost = te:GetResearchCost(tech.Index)
            local boostDesc = ""
            local b = boostsByTech[tech.TechnologyType]
            if b and b.TriggerDescription then boostDesc = cleanStr(Locale.Lookup(b.TriggerDescription)) end
            local boostTag = te:HasBoostBeenTriggered(tech.Index) and "BOOSTED" or "UNBOOSTED"
            local tUnlockStr = techUnlocks[tech.TechnologyType] and table.concat(techUnlocks[tech.TechnologyType], "; ") or ""
            print("LOCKED_TECH|" .. cleanStr(Locale.Lookup(tech.Name)) .. "|" .. tech.TechnologyType .. "|" .. table.concat(missing, ",") .. "|" .. (tech.EraType or "") .. "|" .. boostTag .. "|" .. boostDesc .. "|" .. cost .. "|" .. tUnlockStr)
        end
    end
end
print("{SENTINEL}")
""".replace("{SENTINEL}", SENTINEL).replace("{PLAYER_TRAITS}", _LUA_PLAYER_TRAITS)


def _build_set_ingame(
    name: str,
    gi_table: str,
    type_field: str,
    param: str,
    operation: str,
    blocking: str,
    ok_prefix: str,
) -> str:
    """Shared builder for set_research / set_civic via InGame UI."""
    err_label = "TECH" if "Tech" in gi_table else "CIVIC"
    has_method = "HasTech" if "Tech" in gi_table else "HasCivic"
    player_method = "GetTechs" if "Tech" in gi_table else "GetCulture"
    return f"""
local id = Game.GetLocalPlayer()
local idx = nil
for row in GameInfo.{gi_table}() do
    if row.{type_field} == "{name}" then idx = row.Index; break end
end
if idx == nil then {_bail(f"ERR:{err_label}_NOT_FOUND|{name}")} end
if Players[id]:{player_method}():{has_method}(idx) then
    {_bail(f"ERR:ALREADY_COMPLETED|{name} is already researched")}
end
local params = {{}}
params[PlayerOperations.{param}] = idx
UI.RequestPlayerOperation(id, PlayerOperations.{operation}, params)
local list = NotificationManager.GetList(id)
if list then
    for _, nid in ipairs(list) do
        local e = NotificationManager.Find(id, nid)
        if e and not e:IsDismissed() then
            local bt = e:GetEndTurnBlocking()
            if bt and bt == EndTurnBlockingTypes.{blocking} then
                pcall(function() NotificationManager.SendActivated(id, nid) end)
                pcall(function() NotificationManager.Dismiss(id, nid) end)
            end
        end
    end
end
print("{ok_prefix}|{name}")
print("{SENTINEL}")
"""


def build_set_research(tech_name: str) -> str:
    return _build_set_ingame(
        tech_name,
        "Technologies",
        "TechnologyType",
        "PARAM_TECH_TYPE",
        "RESEARCH",
        "ENDTURN_BLOCKING_RESEARCH",
        "OK:RESEARCHING",
    )


def build_set_civic(civic_name: str) -> str:
    return _build_set_ingame(
        civic_name,
        "Civics",
        "CivicType",
        "PARAM_CIVIC_TYPE",
        "PROGRESS_CIVIC",
        "ENDTURN_BLOCKING_CIVIC",
        "OK:PROGRESSING",
    )


def _build_set_gamecore(
    name: str,
    gi_table: str,
    type_field: str,
    player_method: str,
    setter: str,
    getter: str | None,
    ok_prefix: str,
) -> str:
    """Shared builder for set_research / set_civic via GameCore fallback."""
    err_label = "TECH" if "Tech" in gi_table else "CIVIC"
    verify = ""
    if getter:
        verify = f"""
local now = Players[id]:{player_method}():{getter}()
if now == idx then
    print("{ok_prefix}|{name}")
else
    {_bail(f"ERR:RESEARCH_FAILED|GameCore also failed to set {name}")}
end"""
    else:
        verify = f'\nprint("{ok_prefix}|{name}")'
    has_method = "HasTech" if "Tech" in gi_table else "HasCivic"
    completed_method = "GetTechs" if "Tech" in gi_table else "GetCulture"
    return f"""
local id = Game.GetLocalPlayer()
local idx = nil
for row in GameInfo.{gi_table}() do
    if row.{type_field} == "{name}" then idx = row.Index; break end
end
if idx == nil then {_bail(f"ERR:{err_label}_NOT_FOUND|{name}")} end
if Players[id]:{completed_method}():{has_method}(idx) then
    {_bail(f"ERR:ALREADY_COMPLETED|{name} is already researched")}
end
Players[id]:{player_method}():{setter}(idx){verify}
print("{SENTINEL}")
"""


def build_set_research_gamecore(tech_name: str) -> str:
    """Set tech via GameCore — fallback when InGame RequestPlayerOperation silently fails."""
    return _build_set_gamecore(
        tech_name,
        "Technologies",
        "TechnologyType",
        "GetTechs",
        "SetResearchingTech",
        "GetResearchingTech",
        "OK:RESEARCHING_GAMECORE",
    )


def build_set_civic_gamecore(civic_name: str) -> str:
    """Set civic via GameCore — fallback when InGame RequestPlayerOperation silently fails."""
    return _build_set_gamecore(
        civic_name,
        "Civics",
        "CivicType",
        "GetCulture",
        "SetProgressingCivic",
        None,
        "OK:PROGRESSING_GC",
    )


def parse_tech_civics_response(lines: list[str]) -> TechCivicStatus:
    current_research = "None"
    current_research_turns = -1
    current_civic = "None"
    current_civic_turns = -1
    available_techs: list[TechOption] = []
    available_civics: list[CivicOption] = []
    completed_tech_count = 0
    completed_civic_count = 0
    completed_techs: list[str] = []
    completed_civics: list[str] = []

    locked_civics: list[LockedCivic] = []
    locked_techs: list[LockedTech] = []

    for line in lines:
        if line.startswith("COMPLETED|"):
            parts = line.split("|")
            completed_tech_count = int(parts[1]) if len(parts) > 1 else 0
            completed_civic_count = int(parts[2]) if len(parts) > 2 else 0
        elif line.startswith("COMPLETED_TECHS|"):
            val = line.split("|", 1)[1].strip()
            if val:
                completed_techs = [t.strip() for t in val.split(",") if t.strip()]
        elif line.startswith("COMPLETED_CIVICS|"):
            val = line.split("|", 1)[1].strip()
            if val:
                completed_civics = [c.strip() for c in val.split(",") if c.strip()]
        elif line.startswith("CURRENT|"):
            parts = line.split("|")
            current_research = parts[1]
            current_research_turns = int(parts[2])
            current_civic = parts[3]
            current_civic_turns = int(parts[4])
        elif line.startswith("TECH|"):
            parts = line.split("|")
            if len(parts) >= 9:
                available_techs.append(
                    TechOption(
                        name=parts[1],
                        tech_type=parts[2],
                        cost=int(parts[3]),
                        progress_pct=int(parts[4]),
                        turns=int(parts[5]),
                        boosted=parts[6] == "BOOSTED",
                        boost_desc=parts[7],
                        unlocks=parts[8],
                        prereqs=parts[9] if len(parts) > 9 else "",
                        era=parts[10] if len(parts) > 10 else "",
                        boost_pct=int(parts[11]) if len(parts) > 11 and parts[11] else 40,
                    )
                )
            elif len(parts) >= 3:
                available_techs.append(
                    TechOption(
                        name=parts[1],
                        tech_type=parts[2],
                        cost=0,
                        progress_pct=0,
                        turns=0,
                        boosted=False,
                        boost_desc="",
                        unlocks="",
                    )
                )
        elif line.startswith("CIVIC|"):
            parts = line.split("|")
            if len(parts) >= 8:
                available_civics.append(
                    CivicOption(
                        name=parts[1],
                        civic_type=parts[2],
                        cost=int(parts[3]),
                        progress_pct=int(parts[4]),
                        turns=int(parts[5]),
                        boosted=parts[6] == "BOOSTED",
                        boost_desc=parts[7],
                        prereqs=parts[8] if len(parts) > 8 else "",
                        era=parts[9] if len(parts) > 9 else "",
                        unlocks=parts[10] if len(parts) > 10 else "",
                        boost_pct=int(parts[11]) if len(parts) > 11 and parts[11] else 40,
                    )
                )
            elif len(parts) >= 3:
                available_civics.append(
                    CivicOption(
                        name=parts[1],
                        civic_type=parts[2],
                        cost=0,
                        progress_pct=0,
                        turns=0,
                        boosted=False,
                        boost_desc="",
                    )
                )
        elif line.startswith("LOCKED_CIVIC|"):
            parts = line.split("|")
            if len(parts) >= 4:
                locked_civics.append(
                    LockedCivic(
                        name=parts[1],
                        civic_type=parts[2],
                        missing_prereqs=parts[3].split(","),
                        era=parts[4] if len(parts) > 4 else "",
                        boosted=parts[5] == "BOOSTED" if len(parts) > 5 else False,
                        boost_desc=parts[6] if len(parts) > 6 else "",
                        cost=int(parts[7]) if len(parts) > 7 and parts[7] else 0,
                        unlocks=parts[8] if len(parts) > 8 else "",
                    )
                )
        elif line.startswith("LOCKED_TECH|"):
            parts = line.split("|")
            if len(parts) >= 4:
                locked_techs.append(
                    LockedTech(
                        name=parts[1],
                        tech_type=parts[2],
                        missing_prereqs=parts[3].split(","),
                        era=parts[4] if len(parts) > 4 else "",
                        boosted=parts[5] == "BOOSTED" if len(parts) > 5 else False,
                        boost_desc=parts[6] if len(parts) > 6 else "",
                        cost=int(parts[7]) if len(parts) > 7 and parts[7] else 0,
                        unlocks=parts[8] if len(parts) > 8 else "",
                    )
                )

    return TechCivicStatus(
        current_research=current_research,
        current_research_turns=current_research_turns,
        current_civic=current_civic,
        current_civic_turns=current_civic_turns,
        available_techs=available_techs,
        available_civics=available_civics,
        completed_tech_count=completed_tech_count,
        completed_civic_count=completed_civic_count,
        locked_civics=locked_civics or None,
        locked_techs=locked_techs or None,
        completed_techs=completed_techs,
        completed_civics=completed_civics,
    )
