"""Victory domain — Lua builders and parsers."""

from __future__ import annotations

from civ_mcp.lua._helpers import _LUA_VICTORY_ENABLED, SENTINEL, _int
from civ_mcp.lua.models import (
    DemographicEntry,
    SpaceProject,
    VictoryPlayerProgress,
    VictoryProgress,
)


def build_victory_proximity_query() -> str:
    """InGame: lightweight check for foreign victory threats. Safe for every turn.

    Aligns 1:1 with the in-game World Rankings panel: checks all alive major civs
    (labeling unmet civs anonymously as 'Unmet Player') across Science, Culture,
    Domination, Religious, and Diplomatic victory paths.
    """
    return (
        """
local me = Game.GetLocalPlayer()
local pDiplo = Players[me]:GetDiplomacy()
local myStay = Players[me]:GetCulture():GetStaycationers()
local relCount = {}
local relOwner = {}
local totalMajors = 0
local unmetIdx = 0
local playerLabel = {}
for i = 0, 62 do
    local p = Players[i]
    if p and p:IsMajor() and p:IsAlive() then
        totalMajors = totalMajors + 1
        if i == me or pDiplo:HasMet(i) then
            playerLabel[i] = Locale.Lookup(PlayerConfigurations[i]:GetCivilizationShortDescription()):gsub("|", "/")
        else
            unmetIdx = unmetIdx + 1
            playerLabel[i] = "Unmet Player #" .. unmetIdx
        end
    end
end
for i = 0, 62 do
    local p = Players[i]
    if p and p:IsMajor() and p:IsAlive() then
        local majRel = p:GetReligion():GetReligionInMajorityOfCities()
        if majRel >= 0 then
            relCount[majRel] = (relCount[majRel] or 0) + 1
            if not relOwner[majRel] then
                local creator = -1
                for j = 0, 62 do
                    if Players[j] and Players[j]:IsAlive() and Players[j]:GetReligion():GetReligionTypeCreated() == majRel then creator = j end
                end
                if creator >= 0 and creator ~= me then
                    local rEntry = GameInfo.Religions[majRel]
                    local relName = rEntry and Locale.Lookup(rEntry.Name):gsub("|", "/") or "Unknown"
                    local cLabel = playerLabel[creator] or "Unmet Player"
                    relOwner[majRel] = cLabel .. "|" .. relName
                end
            end
        end
        if i ~= me then
            local lbl = playerLabel[i] or "Unmet Player"
            local okDvp, dvp = pcall(function() return p:GetStats():GetDiplomaticVictoryPoints() end)
            if okDvp and dvp and dvp >= 10 then
                print("DIPLO_THREAT|" .. lbl .. "|" .. dvp)
            end
            local okSvp, svp = pcall(function() return p:GetStats():GetScienceVictoryPoints() end)
            if okSvp and svp and svp > 0 then
                local needed = 50
                pcall(function() needed = p:GetStats():GetScienceVictoryPointsTotalNeeded() end)
                print("SCI_THREAT|" .. lbl .. "|" .. svp .. "|" .. needed)
            end
            local okFt, ft = pcall(function() return p:GetCulture():GetTouristsTo() end)
            if okFt and ft and ft >= 10 and myStay > 0 and ft * 2 >= myStay then
                print("CULTURE_THREAT|" .. lbl .. "|" .. ft .. "|" .. myStay)
            end
            local origCaps = 0
            pcall(function()
                for _, c in p:GetCities():Members() do
                    if c:IsOriginalCapital() then origCaps = origCaps + 1 end
                end
            end)
            if origCaps >= 2 then
                print("DOM_THREAT|" .. lbl .. "|" .. origCaps .. "|" .. totalMajors)
            end
        end
    end
end
for relId, count in pairs(relCount) do
    if relOwner[relId] then
        print("REL_THREAT|" .. relOwner[relId] .. "|" .. count .. "|" .. totalMajors)
    end
end
"""
        + _LUA_VICTORY_ENABLED
        + """
print("{SENTINEL}")
"""
    ).replace("{SENTINEL}", SENTINEL)


def build_victory_progress_query() -> str:
    """Build a Lua query matching the in-game World Rankings + HUD Ribbon (InGame context).

    All alive major civilizations appear in World Rankings (unmet civilizations are
    anonymized as 'Unmet Player #N' with ONLY World Rankings fields; HUD Ribbon
    yields/military/balances are included only for self + met civilizations).
    """
    return f"""
local me = Game.GetLocalPlayer()
local pDiplo = Players[me]:GetDiplomacy()
local pCul = Players[me]:GetCulture()

-- Gathering Storm vs Base space race project chain
local gsSpaceProjects = {{
    "PROJECT_LAUNCH_EARTH_SATELLITE",
    "PROJECT_LAUNCH_MOON_LANDING",
    "PROJECT_LAUNCH_MARS_BASE",
    "PROJECT_LAUNCH_EXOPLANET_EXPEDITION",
    "PROJECT_ORBITAL_LASER",
    "PROJECT_TERRESTRIAL_LASER",
}}
local baseSpaceProjects = {{
    "PROJECT_LAUNCH_EARTH_SATELLITE",
    "PROJECT_LAUNCH_MOON_LANDING",
    "PROJECT_LAUNCH_MARS_HABITAT",
    "PROJECT_LAUNCH_MARS_HYDROPONICS",
    "PROJECT_LAUNCH_MARS_REACTOR",
}}
local activeSpaceList = {{}}
if GameInfo.Projects["PROJECT_LAUNCH_MARS_BASE"] then
    for _, pt in ipairs(gsSpaceProjects) do
        if GameInfo.Projects[pt] then table.insert(activeSpaceList, pt) end
    end
else
    for _, pt in ipairs(baseSpaceProjects) do
        if GameInfo.Projects[pt] then table.insert(activeSpaceList, pt) end
    end
end

local unmetIdx = 0
for i = 0, 62 do
    local p = Players[i]
    if p and p:IsMajor() and p:IsAlive() then
        local isLocal = (i == me)
        local met = isLocal or pDiplo:HasMet(i)
        local name = ""
        if met then
            local cfg = PlayerConfigurations[i]
            name = Locale.Lookup(cfg:GetCivilizationShortDescription()):gsub("|", "/")
        else
            unmetIdx = unmetIdx + 1
            name = "Unmet Player #" .. unmetIdx
        end
        local st = p:GetStats()
        local sciVP = st:GetScienceVictoryPoints() or 0
        local sciNeeded = st:GetScienceVictoryPointsTotalNeeded() or 50
        local sciVPPT = 0
        pcall(function() sciVPPT = st:GetScienceVictoryPointsPerTurn() or 0 end)
        local diploVP = st:GetDiplomaticVictoryPoints() or 0
        local tourism = st:GetTourism() or 0
        local techs = st:GetNumTechsResearched() or 0
        local relCities = st:GetNumCitiesFollowingReligion() or 0
        local stay = p:GetCulture():GetStaycationers() or 0
        local foreignTourists = 0
        pcall(function() foreignTourists = p:GetCulture():GetTouristsTo() or 0 end)
        local hasRel = p:GetReligion():GetReligionTypeCreated() >= 0

        -- Count main space race milestones completed (visible on World Rankings Science tab)
        local spaceDone = 0
        for _, pt in ipairs(activeSpaceList) do
            if pt ~= "PROJECT_ORBITAL_LASER" and pt ~= "PROJECT_TERRESTRIAL_LASER" then
                local pr = GameInfo.Projects[pt]
                if pr then
                    local okP, cnt = pcall(function() return st:GetNumProjectsAdvanced(pr.Index) end)
                    if okP and cnt and cnt > 0 then spaceDone = spaceDone + 1 end
                end
            end
        end

        -- Original capitals held (visible on World Rankings Domination tab)
        local origCapsHeld = 0
        local holdsOwn = false
        pcall(function()
            for _, c in p:GetCities():Members() do
                if c:IsOriginalCapital() then
                    origCapsHeld = origCapsHeld + 1
                    if c:GetOriginalOwner() == i then holdsOwn = true end
                end
            end
        end)

        -- HUD Ribbon fields: ONLY visible for self + met civilizations
        local milStr = 0
        local civics = 0
        local nCities = 0
        local pSci, pCulYield, pGoldNet, pGoldBal, pFaithBal, pFavor = 0, 0, 0, 0, 0, 0
        local spaceports = 0
        if met then
            milStr = st:GetMilitaryStrength() or 0
            pSci = p:GetTechs():GetScienceYield() or 0
            pCulYield = p:GetCulture():GetCultureYield() or 0
            pGoldBal = p:GetTreasury():GetGoldBalance() or 0
            pFaithBal = p:GetReligion():GetFaithBalance() or 0
            pcall(function() pFavor = p:GetFavor() or 0 end)
            if isLocal then
                civics = st:GetNumCivicsCompleted() or 0
                pGoldNet = p:GetTreasury():GetGoldYield() - p:GetTreasury():GetTotalMaintenance()
                for _, city in p:GetCities():Members() do
                    nCities = nCities + 1
                    for _, d in city:GetDistricts():Members() do
                        local dInfo = GameInfo.Districts[d:GetType()]
                        if dInfo and dInfo.DistrictType == "DISTRICT_SPACEPORT" and d:IsComplete() then
                            spaceports = spaceports + 1
                        end
                    end
                end
            else
                -- Only count cities revealed on map (never leak fogged total city count)
                local pVis = PlayersVisibility[me]
                for _, city in p:GetCities():Members() do
                    if pVis and pVis:IsRevealed(city:GetX(), city:GetY()) then
                        nCities = nCities + 1
                    end
                end
                -- Net GPT is visible on trade screen while at peace
                if not pDiplo:IsAtWarWith(i) then
                    pGoldNet = p:GetTreasury():GetGoldYield() - p:GetTreasury():GetTotalMaintenance()
                end
            end
        end

        print("PLAYER|" .. i .. "|" .. name .. "|" .. p:GetScore() .. "|" .. sciVP .. "|" .. sciNeeded .. "|" .. diploVP .. "|" .. tourism .. "|" .. milStr .. "|" .. techs .. "|" .. civics .. "|" .. relCities .. "|" .. stay .. "|" .. tostring(hasRel) .. "|" .. nCities .. "|" .. string.format("%.1f", pSci) .. "|" .. string.format("%.1f", pCulYield) .. "|" .. string.format("%.1f", pGoldNet) .. "|" .. (met and "1" or "0") .. "|" .. (isLocal and "1" or "0") .. "|" .. foreignTourists .. "|" .. sciVPPT .. "|" .. origCapsHeld .. "|" .. string.format("%.0f", pGoldBal) .. "|" .. string.format("%.0f", pFaithBal) .. "|" .. pFavor .. "|" .. spaceDone)
        if isLocal then
            print("SPACE|" .. name .. "|" .. spaceports .. "|" .. sciVP .. "/" .. sciNeeded)
            local pTechs = p:GetTechs()
            for _, projType in ipairs(activeSpaceList) do
                local projRow = GameInfo.Projects[projType]
                if projRow then
                    local projName = Locale.Lookup(projRow.Name):gsub("|", "/")
                    local techType = projRow.PrereqTech or ""
                    local techRow = techType ~= "" and GameInfo.Technologies[techType] or nil
                    local hasTech = (techRow == nil) or pTechs:HasTech(techRow.Index)
                    local advCount = 0
                    pcall(function() advCount = st:GetNumProjectsAdvanced(projRow.Index) or 0 end)
                    local isRepeatable = (projType == "PROJECT_ORBITAL_LASER" or projType == "PROJECT_TERRESTRIAL_LASER")
                    local status = "locked"
                    local progPct, turnsLeft, cost, cityBuild = 0, 0, 0, ""
                    local building = false
                    for _, city in p:GetCities():Members() do
                        local bq = city:GetBuildQueue()
                        local okH, h = pcall(function() return bq:GetCurrentProductionTypeHash() end)
                        if okH and h and h == projRow.Hash then
                            status = "building"
                            building = true
                            pcall(function()
                                turnsLeft = bq:GetTurnsLeft(projRow.Hash)
                                cost = math.floor(bq:GetProductionCost(projRow.Hash))
                                local prog = bq:GetProductionProgress(projRow.Hash)
                                if cost > 0 then progPct = math.floor(prog * 100 / cost) end
                            end)
                            cityBuild = Locale.Lookup(city:GetName()):gsub("|", "/")
                            break
                        end
                    end
                    if not building then
                        if advCount > 0 and not isRepeatable then
                            status = "completed"
                        elseif hasTech then
                            local canBuild = false
                            pcall(function()
                                for _, city in p:GetCities():Members() do
                                    local bq = city:GetBuildQueue()
                                    if bq:CanProduce(projRow.Hash, true) then
                                        cost = math.floor(bq:GetProductionCost(projRow.Hash) or 0)
                                        canBuild = true
                                        break
                                    end
                                end
                            end)
                            status = canBuild and "ready" or "unlocked"
                            if advCount > 0 and isRepeatable then
                                projName = projName .. " (launched x" .. advCount .. ")"
                            end
                        end
                    end
                    print("SPACEPROJ|" .. projType .. "|" .. projName .. "|" .. status .. "|" .. progPct .. "|" .. turnsLeft .. "|" .. cost .. "|" .. techType .. "|" .. tostring(hasTech) .. "|" .. cityBuild)
                end
            end
        end
        if not isLocal then
            local ourTourists = met and pCul:GetTouristsFrom(i) or 0
            local dominant = pCul:IsDominantOver(i)
            print("CULTURE|" .. name .. "|" .. ourTourists .. "|" .. stay .. "|" .. tostring(dominant))
        end
        print("CAPITAL|" .. name .. "|" .. tostring(holdsOwn))
        local majRel = p:GetReligion():GetReligionInMajorityOfCities()
        local relName = "none"
        if majRel >= 0 then
            local r = GameInfo.Religions[majRel]
            if r then relName = r.ReligionType end
        end
        print("RELMAJ|" .. name .. "|" .. relName)
        local createdRel = p:GetReligion():GetReligionTypeCreated()
        if createdRel >= 0 then
            local rEntry = GameInfo.Religions[createdRel]
            local fName = rEntry and Locale.Lookup(rEntry.Name):gsub("|", "/") or "Unknown"
            print("RELFOUNDED|" .. name .. "|" .. fName)
        end
    end
end
local nMajors = 0
local nRels = 0
for i = 0, 62 do
    if Players[i] and Players[i]:IsMajor() and Players[i]:IsAlive() then
        nMajors = nMajors + 1
        if Players[i]:GetReligion():GetReligionTypeCreated() >= 0 then nRels = nRels + 1 end
    end
end
print("RELSLOTS|" .. nRels .. "|" .. (math.floor(nMajors / 2) + 1))
{_LUA_VICTORY_ENABLED}
print("{SENTINEL}")
"""


def parse_victory_progress_response(lines: list[str]) -> VictoryProgress:
    """Parse victory progress from Lua output."""
    players: list[VictoryPlayerProgress] = []
    our_tourists: dict[str, int] = {}
    their_stay: dict[str, int] = {}
    capitals: dict[str, bool] = {}
    rel_majority: dict[str, str] = {}
    rel_founded_names: dict[str, str] = {}
    religions_founded = 0
    religions_max = 0
    demographics: dict[str, DemographicEntry] = {}
    space_projects: list[SpaceProject] = []
    enabled_victories: set[str] = set()

    for line in lines:
        if line.startswith("PLAYER|"):
            p = line.split("|")
            if len(p) < 14:
                continue
            players.append(
                VictoryPlayerProgress(
                    player_id=int(p[1]),
                    name=p[2],
                    score=_int(p[3]),
                    science_vp=_int(p[4]),
                    science_vp_needed=_int(p[5]),
                    diplomatic_vp=_int(p[6]),
                    tourism=_int(p[7]),
                    military_strength=_int(p[8]),
                    techs_researched=_int(p[9]),
                    civics_completed=_int(p[10]),
                    religion_cities=_int(p[11]),
                    staycationers=_int(p[12]),
                    has_religion=p[13] == "true",
                    num_cities=_int(p[14]) if len(p) > 14 else 0,
                    science_yield=float(p[15]) if len(p) > 15 else 0.0,
                    culture_yield=float(p[16]) if len(p) > 16 else 0.0,
                    gold_yield=float(p[17]) if len(p) > 17 else 0.0,
                    is_met=(p[18] == "1") if len(p) > 18 else (not p[2].startswith("Unmet")),
                    is_local=(p[19] == "1") if len(p) > 19 else False,
                    foreign_tourists=_int(p[20]) if len(p) > 20 else 0,
                    science_vp_per_turn=_int(p[21]) if len(p) > 21 else 0,
                    original_capitals_held=_int(p[22]) if len(p) > 22 else 1,
                    gold_balance=float(p[23]) if len(p) > 23 else 0.0,
                    faith_balance=float(p[24]) if len(p) > 24 else 0.0,
                    diplomatic_favor=_int(p[25]) if len(p) > 25 else 0,
                    space_projects_done=_int(p[26]) if len(p) > 26 else 0,
                )
            )
        elif line.startswith("SPACE|"):
            p = line.split("|")
            if len(p) >= 4:
                sp_name = p[1]
                sp_ports = int(p[2])
                sp_prog = p[3]
                for pl in players:
                    if pl.name == sp_name:
                        pl.spaceports = sp_ports
                        pl.space_progress = sp_prog
                        break
        elif line.startswith("CULTURE|"):
            p = line.split("|")
            if len(p) >= 5:
                our_tourists[p[1]] = int(p[2])
                their_stay[p[1]] = int(p[3])
        elif line.startswith("CAPITAL|"):
            p = line.split("|")
            if len(p) >= 3:
                capitals[p[1]] = p[2] == "true"
        elif line.startswith("RELMAJ|"):
            p = line.split("|")
            if len(p) >= 3:
                rel_majority[p[1]] = p[2]
        elif line.startswith("RELFOUNDED|"):
            p = line.split("|")
            if len(p) >= 3:
                rel_founded_names[p[1]] = p[2]
        elif line.startswith("RELSLOTS|"):
            p = line.split("|")
            if len(p) >= 3:
                religions_founded = int(p[1])
                religions_max = int(p[2])
        elif line.startswith("SPACEPROJ|"):
            p = line.split("|")
            if len(p) >= 9:
                space_projects.append(
                    SpaceProject(
                        project_type=p[1],
                        name=p[2],
                        status=p[3],
                        progress_pct=int(p[4]),
                        turns_remaining=int(p[5]),
                        cost=int(p[6]),
                        tech_prereq=p[7],
                        has_tech=p[8] == "true",
                        city_name=p[9] if len(p) > 9 else "",
                    )
                )
        elif line.startswith("DEMO|"):
            p = line.split("|")
            if len(p) >= 6:
                demographics[p[1]] = DemographicEntry(
                    rank=int(p[2]),
                    value=float(p[3]),
                    best=float(p[4]),
                    average=float(p[5]),
                    worst=float(p[6]) if len(p) > 6 else float(p[5]),
                )
        elif line.startswith("VENABLED|"):
            enabled_victories.add(line.split("|", 1)[1])

    return VictoryProgress(
        players=players,
        our_tourists_from=our_tourists,
        their_staycationers=their_stay,
        capitals_held=capitals,
        religion_majority=rel_majority,
        religion_founded_names=rel_founded_names,
        religions_founded=religions_founded,
        religions_max=religions_max,
        demographics=demographics,
        space_projects=space_projects,
        enabled_victories=enabled_victories,
    )
