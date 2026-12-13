"""Governance domain — Lua builders and parsers."""

from __future__ import annotations

from civ_mcp.lua._helpers import (
    SENTINEL,
    _LUA_XP_THRESHOLD,
    _bail,
    _bail_lua,
    _int,
    _lua_get_city,
    _lua_get_unit,
    _lua_get_unit_gamecore,
)
from civ_mcp.lua.models import (
    AppointedGovernor,
    CityStateInfo,
    DedicationChoice,
    DedicationStatus,
    FreeCityInfo,
    EnvoyStatus,
    GovernmentOption,
    GovernmentStatus,
    GovernorInfo,
    GovernorPromotion,
    GovernorStatus,
    PolicyInfo,
    PolicySlot,
    PromotionOption,
    UnitPromotionStatus,
)


def build_policies_query() -> str:
    """Read current government, policy slots, swap cost, and ALL unlocked policies (InGame context)."""
    return """
local me = Game.GetLocalPlayer()
local pCulture = Players[me]:GetCulture()
local function cleanStr(s)
    if not s then return "" end
    local out = tostring(s):gsub("|", "/"):gsub("[\\r\\n]+", " ")
    return out
end
local govIdx = pCulture:GetCurrentGovernment()
local govName = "None"
local govType = "NONE"
local inhBonus = ""
local accBonus = ""
if govIdx and govIdx >= 0 then
    local govEntry = GameInfo.Governments[govIdx]
    if govEntry then
        govName = cleanStr(Locale.Lookup(govEntry.Name))
        govType = govEntry.GovernmentType
        if govEntry.InherentBonusDesc then inhBonus = cleanStr(Locale.Lookup(govEntry.InherentBonusDesc)) end
        if govEntry.AccumulatedBonusShortDesc then
            accBonus = cleanStr(Locale.Lookup(govEntry.AccumulatedBonusShortDesc))
        elseif govEntry.AccumulatedBonusDesc then
            accBonus = cleanStr(Locale.Lookup(govEntry.AccumulatedBonusDesc))
        end
    end
end
local numSlots = pCulture:GetNumPolicySlots()
local unlockCost = 0
local policyChanged = false
local govChanged = false
local canChangeGov = false
local policyChangeFree = false
pcall(function() unlockCost = pCulture:GetCostToUnlockPolicies() or 0 end)
pcall(function() policyChanged = pCulture:PolicyChangeMade() == true end)
pcall(function() govChanged = pCulture:GovernmentChangeMade() == true end)
pcall(function() canChangeGov = pCulture:CanChangeGovernmentAtAll() == true end)
pcall(function()
    policyChangeFree = (not policyChanged) and ((pCulture:CivicCompletedThisTurn() == true) or (pCulture:GetNumPolicySlotsOpen() > 0) or (unlockCost == 0))
end)
print("GOV|" .. govType .. "|" .. govName .. "|" .. numSlots .. "|" .. inhBonus .. "|" .. accBonus .. "|" .. (policyChangeFree and "1" or "0") .. "|" .. unlockCost .. "|" .. (policyChanged and "1" or "0") .. "|" .. (govChanged and "1" or "0") .. "|" .. (canChangeGov and "1" or "0"))
local slotNames = {[0]="SLOT_ECONOMIC", [1]="SLOT_MILITARY", [2]="SLOT_DIPLOMATIC", [3]="SLOT_WILDCARD", [4]="SLOT_WILDCARD"}
local slottedIdx = {}
for s = 0, numSlots - 1 do
    local slotType = slotNames[pCulture:GetSlotType(s)] or ("SLOT_" .. pCulture:GetSlotType(s))
    local policyIdx = pCulture:GetSlotPolicy(s)
    local policyType = "NONE"
    local policyName = "Empty"
    local policyDesc = ""
    if policyIdx >= 0 then
        slottedIdx[policyIdx] = true
        local pe = GameInfo.Policies[policyIdx]
        if pe then
            policyType = pe.PolicyType
            policyName = cleanStr(Locale.Lookup(pe.Name))
            policyDesc = cleanStr(Locale.Lookup(pe.Description))
        end
    end
    print("SLOT|" .. s .. "|" .. slotType .. "|" .. policyType .. "|" .. policyName .. "|" .. policyDesc)
end
for policy in GameInfo.Policies() do
    if pCulture:IsPolicyUnlocked(policy.Index) then
        local isSlotted = slottedIdx[policy.Index] == true
        local slotType = policy.GovernmentSlotType or "SLOT_WILDCARD"
        local name = cleanStr(Locale.Lookup(policy.Name))
        local desc = cleanStr(Locale.Lookup(policy.Description))
        print("AVAIL|" .. policy.PolicyType .. "|" .. name .. "|" .. desc .. "|" .. slotType .. "|" .. (isSlotted and "1" or "0"))
    end
end
print("{SENTINEL}")
""".replace("{SENTINEL}", SENTINEL)


def build_set_policies(assignments: dict[int, str]) -> str:
    """Set policy cards in government slots (InGame context).

    assignments maps slot_index -> policy_type string.
    Slots not listed keep their current policy. Use "NONE" to explicitly clear a slot.
    Three-step: pre-checks (before UNLOCK), UNLOCK_POLICIES, then RequestPolicyChanges.

    Pre-checks run before UNLOCK_POLICIES because CanSlotPolicy is reliable there.
    It becomes stale same-frame after UNLOCK_POLICIES in the same Lua string.
    """
    pre_checks = []  # policy lookup + CanSlotPolicy + type check — BEFORE UNLOCK_POLICIES
    add_entries = []  # addList[slot] = hash — AFTER UNLOCK_POLICIES
    clear_entries = []  # clearList entries — only slots we're touching

    for slot_idx, policy_type in assignments.items():
        # Always clear the slot we're about to reassign (or explicitly clearing)
        clear_entries.append(f"table.insert(clearList, {slot_idx})")

        if policy_type.upper() == "NONE":
            # Explicit clear — add to clearList but skip addList/pre-checks
            continue

        pre_checks.append(
            f'local pe_{slot_idx} = GameInfo.Policies["{policy_type}"]; '
            f"if pe_{slot_idx} == nil then {_bail(f'ERR:POLICY_NOT_FOUND|{policy_type}')} end; "
            # CanSlotPolicy pre-check (reliable before UNLOCK_POLICIES).
            # CanSlotPolicy returns false when the policy is already in that exact slot,
            # so we also check alreadyThere to avoid false positives on replace-in-place.
            f"local canSlot_{slot_idx} = pCulture:CanSlotPolicy(pe_{slot_idx}.Index, {slot_idx}); "
            f"local alreadyThere_{slot_idx} = (pCulture:GetSlotPolicy({slot_idx}) == pe_{slot_idx}.Index); "
            f"if not canSlot_{slot_idx} and not alreadyThere_{slot_idx} then "
            f'local pType_{slot_idx} = pe_{slot_idx}.GovernmentSlotType or "unknown"; '
            f"local st_{slot_idx} = pCulture:GetSlotType({slot_idx}); "
            f'local sName_{slot_idx} = slotNames[st_{slot_idx}] or ("type_" .. st_{slot_idx}); '
            f"{_bail_lua(f''' "ERR:CANNOT_SLOT|{policy_type} (" .. pType_{slot_idx} .. ") rejected for slot {slot_idx} (" .. sName_{slot_idx} .. ")" ''')} end; "
            # Belt-and-suspenders type string check, now covers Economic/Military/Diplomatic (sType < 3)
            f"local sType_{slot_idx} = pCulture:GetSlotType({slot_idx}); "
            f"local pSlot_{slot_idx} = slotTypeMap[pe_{slot_idx}.GovernmentSlotType] or -1; "
            f"if sType_{slot_idx} < 3 and pSlot_{slot_idx} ~= sType_{slot_idx} "
            f"  and pe_{slot_idx}.GovernmentSlotType ~= 'SLOT_WILDCARD' then "
            f'local sName = slotNames[sType_{slot_idx}] or "unknown"; '
            f'local pType = pe_{slot_idx}.GovernmentSlotType or "unknown"; '
            f"{_bail_lua(f''' "ERR:SLOT_MISMATCH|{policy_type} (" .. pType .. ") cannot go in slot {slot_idx} (" .. sName .. ")" ''')} end"
        )
        add_entries.append(f"addList[{slot_idx}] = pe_{slot_idx}.Hash")

    pre_lua = "; ".join(pre_checks)
    add_lua = "; ".join(add_entries)
    clear_lua = "; ".join(clear_entries)

    return f"""
local me = Game.GetLocalPlayer()
local pCulture = Players[me]:GetCulture()
local numSlots = pCulture:GetNumPolicySlots()
if numSlots <= 0 then {_bail("ERR:NO_GOVERNMENT|No government selected")} end
local slotNames = {{[0]="Economic", [1]="Military", [2]="Diplomatic", [3]="Wildcard", [4]="Wildcard"}}
local slotTypeMap = {{SLOT_ECONOMIC=0, SLOT_MILITARY=1, SLOT_DIPLOMATIC=2, SLOT_WILDCARD=3, SLOT_GREAT_PERSON=4}}
{pre_lua}
UI.RequestPlayerOperation(me, PlayerOperations.UNLOCK_POLICIES, {{}})
local clearList = {{}}
{clear_lua}
local addList = {{}}
{add_lua}
pCulture:RequestPolicyChanges(clearList, addList)
print("OK:POLICIES_SET|Policies updated. Use get_policies to verify.")
print("{SENTINEL}")
"""


def build_governors_query() -> str:
    """Read governor status, appointed governors, and available types (InGame context)."""
    return """
local me = Game.GetLocalPlayer()
local pGovs = Players[me]:GetGovernors()
local pts = pGovs:GetGovernorPoints()
local spent = pGovs:GetGovernorPointsSpent()
local canAppoint = pGovs:CanAppoint() and "1" or "0"
local ssByGov = {}
local joinedSS = ""
if GameInfo.SecretSocieties then
    for ss in GameInfo.SecretSocieties() do
        if ss.GovernorType then ssByGov[ss.GovernorType] = ss end
    end
    if pGovs.GetSecretSociety then
        local okSS, ssHash = pcall(function() return pGovs:GetSecretSociety() end)
        if okSS and ssHash and ssHash ~= -1 then
            local ssDef = GameInfo.SecretSocieties[ssHash]
            if ssDef then
                joinedSS = Locale.Lookup(ssDef.Name):gsub("|", "/")
            end
        end
    end
end
print("STATUS|" .. pts .. "|" .. spent .. "|" .. canAppoint .. "|" .. joinedSS)
local appointedTypes = {}
for row in GameInfo.Governors() do
    local isSS = ssByGov[row.GovernorType] ~= nil
    if ((row.TransitionStrength and row.TransitionStrength > 0) or isSS) and pGovs:HasGovernor(row.Hash) then
        appointedTypes[row.GovernorType] = true
        local g = pGovs:GetGovernor(row.Hash)
        local gName = Locale.Lookup(row.Name)
        local gTitle = Locale.Lookup(row.Title)
        local cityID = -1
        local cityName = "Unassigned"
        local established = "0"
        local turnsLeft = 0
        local assignedCity = g:GetAssignedCity()
        if assignedCity then
            cityID = assignedCity:GetID()
            cityName = Locale.Lookup(assignedCity:GetName())
            established = g:IsEstablished() and "1" or "0"
            if not g:IsEstablished() then turnsLeft = g:GetTurnsToEstablish() end
        end
        local promoPrereqs = {}
        pcall(function()
            for pr in GameInfo.GovernorPromotionPrereqs() do
                if not promoPrereqs[pr.GovernorPromotionType] then promoPrereqs[pr.GovernorPromotionType] = {} end
                local pRow = GameInfo.GovernorPromotions[pr.PrereqGovernorPromotion]
                local preName = pr.PrereqGovernorPromotion
                if pRow then
                    preName = Locale.Lookup(pRow.Name):gsub("|", "/"):gsub(",", " ")
                end
                table.insert(promoPrereqs[pr.GovernorPromotionType], preName)
            end
        end)
        local promoEraLock = {}
        pcall(function()
            if GameInfo.GovernorPromotionConditions then
                for pc in GameInfo.GovernorPromotionConditions() do
                    if pc.EarliestGameEraType then
                        promoEraLock[pc.GovernorPromotionType] = pc.EarliestGameEraType
                    end
                end
            end
        end)
        print("APPOINTED|" .. row.GovernorType .. "|" .. gName:gsub("|","/") .. "|" .. gTitle:gsub("|","/") .. "|" .. cityID .. "|" .. cityName:gsub("|","/") .. "|" .. established .. "|" .. turnsLeft .. "|" .. (isSS and "1" or "0"))
        for promo in GameInfo.GovernorPromotionSets() do
            if promo.GovernorType == row.GovernorType then
                local promoRow = GameInfo.GovernorPromotions[promo.GovernorPromotion]
                if promoRow then
                    local hasPromo = false
                    pcall(function() hasPromo = g:HasPromotion(promoRow.Hash) or g:HasPromotion(promoRow.Index) end)
                    local pName = Locale.Lookup(promoRow.Name):gsub("|", "/")
                    local pDesc = Locale.Lookup(promoRow.Description):gsub("|", "/"):gsub("[\\r\\n]+", " ")
                    local lvl = promoRow.Level or 0
                    local col = promoRow.Column or 0
                    local preStr = promoPrereqs[promoRow.GovernorPromotionType] and table.concat(promoPrereqs[promoRow.GovernorPromotionType], ",") or ""
                    local eraReq = promoEraLock[promoRow.GovernorPromotionType] or ""
                    local tag = hasPromo and "GOV_OWNED_PROMO|" or "GOV_PROMO|"
                    print(tag .. row.GovernorType .. "|" .. promoRow.GovernorPromotionType .. "|" .. pName .. "|" .. pDesc .. "|" .. lvl .. "|" .. col .. "|" .. preStr .. "|" .. eraReq)
                end
            end
        end
    end
end
for gov in GameInfo.Governors() do
    local isSS = ssByGov[gov.GovernorType] ~= nil
    local canEver = true
    if pGovs.CanEverAppointGovernor then
        local okCan, res = pcall(function() return pGovs:CanEverAppointGovernor(gov.Hash) end)
        if okCan then canEver = res end
    end
    if ((gov.TransitionStrength and gov.TransitionStrength > 0) or isSS) and not appointedTypes[gov.GovernorType] and canEver then
        local gName = Locale.Lookup(gov.Name)
        local gTitle = Locale.Lookup(gov.Title)
        local gDesc = gov.Description and Locale.Lookup(gov.Description):gsub("|", "/"):gsub("\\n", " ") or ""
        print("AVAILABLE|" .. gov.GovernorType .. "|" .. gName:gsub("|","/") .. "|" .. gTitle:gsub("|","/") .. "|" .. gDesc .. "|" .. (isSS and "1" or "0"))
        for promo in GameInfo.GovernorPromotionSets() do
            if promo.GovernorType == gov.GovernorType then
                local promoRow = GameInfo.GovernorPromotions[promo.GovernorPromotion]
                if promoRow then
                    local pName = Locale.Lookup(promoRow.Name)
                    local pDesc = Locale.Lookup(promoRow.Description):gsub("|", "/"):gsub("\\n", " ")
                    local lvl = promoRow.Level or 0
                    local col = promoRow.Column or 0
                    print("GOV_PROMO|" .. gov.GovernorType .. "|" .. promoRow.GovernorPromotionType .. "|" .. pName:gsub("|","/") .. "|" .. pDesc .. "|" .. lvl .. "|" .. col)
                end
            end
        end
    end
end
print("{SENTINEL}")
""".replace("{SENTINEL}", SENTINEL)


def build_appoint_governor(governor_type: str) -> str:
    """Appoint a new governor (InGame context)."""
    return f"""
local me = Game.GetLocalPlayer()
local pGovs = Players[me]:GetGovernors()
if not pGovs:CanAppoint() then {_bail("ERR:CANNOT_APPOINT|No governor points available")} end
local gov = GameInfo.Governors["{governor_type}"]
if gov == nil then {_bail(f"ERR:GOVERNOR_NOT_FOUND|{governor_type}")} end
if PlayerOperations.APPOINT_GOVERNOR == nil then {_bail("ERR:API_MISSING|PlayerOperations.APPOINT_GOVERNOR is nil")} end
if PlayerOperations.PARAM_GOVERNOR_TYPE == nil then {_bail("ERR:API_MISSING|PlayerOperations.PARAM_GOVERNOR_TYPE is nil")} end
local prePts = pGovs:GetGovernorPointsSpent()
local params = {{}}
params[PlayerOperations.PARAM_GOVERNOR_TYPE] = gov.Index
UI.RequestPlayerOperation(me, PlayerOperations.APPOINT_GOVERNOR, params)
local postPts = pGovs:GetGovernorPointsSpent()
if postPts > prePts then
    print("OK:APPOINTED|" .. Locale.Lookup(gov.Name) .. " (" .. Locale.Lookup(gov.Title) .. ")")
else
    print("OK:APPOINT_REQUESTED|" .. Locale.Lookup(gov.Name) .. " — verify with get_governors()")
end
print("{SENTINEL}")
"""


def build_assign_governor(governor_type: str, city_id: int) -> str:
    """Assign a governor to a city (InGame context)."""
    return f"""
{_lua_get_city(city_id)}
local gov = GameInfo.Governors["{governor_type}"]
if gov == nil then {_bail(f"ERR:GOVERNOR_NOT_FOUND|{governor_type}")} end
if PlayerOperations.ASSIGN_GOVERNOR == nil then {_bail("ERR:API_MISSING|PlayerOperations.ASSIGN_GOVERNOR is nil")} end
local params = {{}}
params[PlayerOperations.PARAM_GOVERNOR_TYPE] = gov.Index
params[PlayerOperations.PARAM_CITY_DEST] = pCity:GetID()
params[PlayerOperations.PARAM_PLAYER_ONE] = me
UI.RequestPlayerOperation(me, PlayerOperations.ASSIGN_GOVERNOR, params)
print("OK:ASSIGNED|" .. Locale.Lookup(gov.Name) .. " to " .. Locale.Lookup(pCity:GetName()))
print("{SENTINEL}")
"""


def build_promote_governor(governor_type: str, promotion_type: str) -> str:
    """Promote a governor with a new ability (InGame context).

    Uses PROMOTE_GOVERNOR operation (NOT APPOINT_GOVERNOR).
    Both governor and promotion use .Index (NOT .Hash).
    Source: GovernorDetailsPanel.lua — SetVoid1(m_GovernorIndex), SetVoid2(kPromotion.Index)
    """
    return f"""
local me = Game.GetLocalPlayer()
local pGovs = Players[me]:GetGovernors()
local gov = GameInfo.Governors["{governor_type}"]
if gov == nil then {_bail(f"ERR:GOVERNOR_NOT_FOUND|{governor_type}")} end
if not pGovs:HasGovernor(gov.Hash) then {_bail(f"ERR:NOT_APPOINTED|{governor_type} not appointed")} end
local promo = GameInfo.GovernorPromotions["{promotion_type}"]
if promo == nil then {_bail(f"ERR:PROMOTION_NOT_FOUND|{promotion_type}")} end
local g = pGovs:GetGovernor(gov.Hash)
-- Check HasPromotion BEFORE CanPromoteGovernor so the agent gets
-- a specific "already earned" error instead of a generic "can't promote"
if g:HasPromotion(promo.Index) then {_bail(f"ERR:ALREADY_PROMOTED|{promotion_type} already earned")} end
local pts = pGovs:GetGovernorPoints() - pGovs:GetGovernorPointsSpent()
if pts <= 0 then {_bail("ERR:CANNOT_PROMOTE|No governor points available (0 remaining)")} end
if not pGovs:CanPromoteGovernor(gov.Hash) then {_bail("ERR:CANNOT_PROMOTE|Governor has no available promotions")} end
-- Check prerequisites (OR-based: need at least one satisfied)
local prereqs = {{}}
for row in GameInfo.GovernorPromotionPrereqs() do
    if row.GovernorPromotionType == "{promotion_type}" then
        table.insert(prereqs, row.PrereqGovernorPromotion)
    end
end
if #prereqs > 0 then
    local anyMet = false
    local names = {{}}
    for _, reqType in ipairs(prereqs) do
        local reqRow = GameInfo.GovernorPromotions[reqType]
        if reqRow and g:HasPromotion(reqRow.Index) then anyMet = true; break end
        if reqRow then table.insert(names, Locale.Lookup(reqRow.Name)) end
    end
    if not anyMet then print("ERR:PREREQ_NOT_MET|{promotion_type} requires one of: " .. table.concat(names, ", ")); print("{SENTINEL}"); return end
end
local params = {{}}
params[PlayerOperations.PARAM_GOVERNOR_TYPE] = gov.Index
params[PlayerOperations.PARAM_GOVERNOR_PROMOTION_TYPE] = promo.Index
UI.RequestPlayerOperation(me, PlayerOperations.PROMOTE_GOVERNOR, params)
print("OK:PROMOTED|" .. Locale.Lookup(gov.Name) .. " with " .. Locale.Lookup(promo.Name))
print("{SENTINEL}")
"""


def build_unit_promotions_query(unit_index: int) -> str:
    """List available promotions for a unit (GameCore context)."""
    return f"""
{_lua_get_unit_gamecore(unit_index)}
local x, y = unit:GetX(), unit:GetY()
if x == -9999 then {_bail("ERR:UNIT_CONSUMED")} end
local typeIdx = unit:GetType()
if typeIdx == nil then {_bail("ERR:UNIT_NO_TYPE")} end
local info = GameInfo.Units[typeIdx]
local ut = info and info.UnitType or "UNKNOWN"
local promClass = info and info.PromotionClass or ""
print("UNIT|" .. {unit_index} .. "|" .. (unit:GetID() % 65536) .. "|" .. ut)
local exp = unit:GetExperience()
{_LUA_XP_THRESHOLD}
print("XP|" .. xp .. "|" .. xpNeeded .. "|" .. xpPromoCount)
if xp < xpNeeded then
    print("{SENTINEL}")
    return
end
local prereqMap = {{}}
for row in GameInfo.UnitPromotionPrereqs() do
    local pt = row.UnitPromotion
    if not prereqMap[pt] then prereqMap[pt] = {{}} end
    table.insert(prereqMap[pt], row.PrereqUnitPromotion)
end
for promo in GameInfo.UnitPromotions() do
    if promo.PromotionClass == promClass then
        if not exp:HasPromotion(promo.Index) then
            local prereqs = prereqMap[promo.UnitPromotionType]
            local prereqMet = true
            if prereqs and #prereqs > 0 then
                prereqMet = false
                for _, reqType in ipairs(prereqs) do
                    local reqInfo = GameInfo.UnitPromotions[reqType]
                    if reqInfo and exp:HasPromotion(reqInfo.Index) then
                        prereqMet = true
                        break
                    end
                end
            end
            if prereqMet then
                local canPromote = false
                pcall(function() canPromote = exp:CanPromote(promo.Index) end)
                if canPromote then
                    local name = Locale.Lookup(promo.Name)
                    local desc = Locale.Lookup(promo.Description):gsub("|","/"):gsub("\\n"," ")
                    print("PROMO|" .. promo.UnitPromotionType .. "|" .. name:gsub("|","/") .. "|" .. desc)
                end
            end
        end
    end
end
print("{SENTINEL}")
"""


def build_promote_unit(unit_index: int, promotion_type: str) -> str:
    """Apply a promotion to a unit (GameCore context).

    Uses GameCore SetPromotion because InGame RequestCommand(PROMOTE)
    silently fails (persistent bug across Games 1, 4, and 5).
    """
    return f"""
{_lua_get_unit_gamecore(unit_index)}
local x, y = unit:GetX(), unit:GetY()
if x == -9999 then {_bail("ERR:UNIT_CONSUMED")} end
local promo = GameInfo.UnitPromotions["{promotion_type}"]
if promo == nil then {_bail(f"ERR:PROMOTION_NOT_FOUND|{promotion_type}")} end
local exp = unit:GetExperience()
if exp == nil then {_bail("ERR:NO_EXPERIENCE|Unit has no experience object")} end
-- XP-threshold gate: prevent infinite promotions from SetPromotion desync.
local ui = GameInfo.Units[unit:GetType()]
local promClass = ui and ui.PromotionClass or ""
{_LUA_XP_THRESHOLD}
if xp < xpNeeded then {_bail_lua('"ERR:INSUFFICIENT_XP|Have " .. xp .. " XP, need " .. xpNeeded .. " for promotion " .. (xpPromoCount + 1) .. " (have " .. xpPromoCount .. " already)"')} end
local canPromote = false
pcall(function() canPromote = exp:CanPromote(promo.Index) end)
if not canPromote then {_bail("ERR:CANNOT_PROMOTE|Unit cannot receive this promotion (wrong class, missing prereq, or insufficient XP)")} end
if exp:HasPromotion(promo.Index) then {_bail(f"ERR:ALREADY_HAS_PROMOTION|{promotion_type}")} end
exp:SetPromotion(promo.Index)
if not exp:HasPromotion(promo.Index) then {_bail("ERR:PROMOTION_FAILED|SetPromotion did not apply")} end
-- Sync engine state: zero out stored promotions so the engine stops
-- generating ENDTURN_BLOCKING_UNIT_PROMOTION notifications.
-- ChangeStoredPromotions(-1) is insufficient when stored > 1 (e.g. unit
-- earned enough XP for two promotions). Read the current count and zero it.
local stored = 0
pcall(function() stored = exp:GetStoredPromotions() end)
if stored > 0 then
    pcall(function() exp:ChangeStoredPromotions(-stored) end)
end
-- Verify: if stored is still > 0 after zeroing, log it for diagnostics
local storedAfter = 0
pcall(function() storedAfter = exp:GetStoredPromotions() end)
pcall(function() unit:SetDamage(0) end)
local promoName = Locale.Lookup(promo.Name)
print("OK:PROMOTED|" .. promoName .. "|stored:" .. stored .. "->" .. storedAfter)
print("{SENTINEL}")
"""


def build_city_states_query() -> str:
    """List known city-states with envoy counts, quests, suzerain bonus, and levy cost (InGame context)."""
    return r"""
local me = Game.GetLocalPlayer()
local pInfluence = Players[me]:GetInfluence()
local pDiplo = Players[me]:GetDiplomacy()
local pVis = PlayersVisibility and PlayersVisibility[me] or nil
local qMgr = Game.GetQuestsManager()
local function cleanStr(s)
    if not s then return "" end
    local out = tostring(s):gsub("|", "/"):gsub("[\r\n]+", " ")
    return out
end
local infPts, infPT, infThresh = 0, 0, 0
pcall(function()
    infPts = pInfluence:GetPointsEarned() or 0
    infPT = pInfluence:GetPointsPerTurn() or 0
    infThresh = pInfluence:GetPointsThreshold() or 0
end)
print("TOKENS|" .. pInfluence:GetTokensToGive() .. "|" .. string.format("%.1f", infPts) .. "|" .. string.format("%.1f", infPT) .. "|" .. math.floor(infThresh))
local csTypeMap = {}
csTypeMap["LEADER_MINOR_CIV_SCIENTIFIC"] = "Scientific"
csTypeMap["LEADER_MINOR_CIV_CULTURAL"] = "Cultural"
csTypeMap["LEADER_MINOR_CIV_MILITARISTIC"] = "Militaristic"
csTypeMap["LEADER_MINOR_CIV_RELIGIOUS"] = "Religious"
csTypeMap["LEADER_MINOR_CIV_TRADE"] = "Trade"
csTypeMap["LEADER_MINOR_CIV_INDUSTRIAL"] = "Industrial"
for i = 0, 62 do
    if Players[i] and Players[i]:IsAlive() and Players[i]:IsMajor() == false and Players[i]:IsBarbarian() == false then
        local cfg = PlayerConfigurations[i]
        local civType = (cfg and cfg.GetCivilizationTypeName and cfg:GetCivilizationTypeName()) or ""
        local leaderType = (cfg and cfg.GetLeaderTypeName and cfg:GetLeaderTypeName()) or ""
        local isFreeCities = (i == 62 or civType == "CIVILIZATION_FREE_CITIES" or leaderType == "LEADER_FREE_CITIES")
        if isFreeCities then
            pcall(function()
                local cities = Players[i]:GetCities()
                if cities and pVis then
                    for _, city in cities:Members() do
                        local cx, cy = city:GetX(), city:GetY()
                        if pVis:IsRevealed(cx, cy) then
                            local cname = cleanStr(Locale.Lookup(city:GetName()))
                            local pop = city:GetPopulation() or 0
                            print("FREE_CITY|" .. cname .. "|" .. cx .. "|" .. cy .. "|" .. pop)
                        end
                    end
                end
            end)
        elseif pDiplo:HasMet(i) then
            local name = cleanStr(Locale.Lookup(cfg:GetPlayerName()))
            local csType = "Unknown"
            local leader = GameInfo.Leaders[leaderType]
            if leader and leader.InheritFrom then
                csType = csTypeMap[leader.InheritFrom] or leader.InheritFrom
            end
            local suzBonus = ""
            pcall(function()
                for lt in GameInfo.LeaderTraits() do
                    if lt.LeaderType == leaderType and lt.TraitType and not lt.TraitType:find("MINOR_CIV_DEFAULT") then
                        local tr = GameInfo.Traits[lt.TraitType]
                        if tr and tr.Description then
                            suzBonus = cleanStr(Locale.Lookup(tr.Description))
                            break
                        end
                    end
                end
            end)
            local csInfluence = Players[i]:GetInfluence()
            local envoys = csInfluence:GetTokensReceived(me)
            local suzID = csInfluence:GetSuzerain() or -1
            local suzName = "None"
            local suzEnvoys = 0
            if suzID >= 0 and suzID ~= 63 then
                suzEnvoys = csInfluence:GetTokensReceived(suzID) or 0
                if suzID == me or pDiplo:HasMet(suzID) then
                    local sCfg = PlayerConfigurations[suzID]
                    if sCfg then suzName = cleanStr(Locale.Lookup(sCfg:GetCivilizationShortDescription())) end
                else
                    suzName = "Unmet Civilization"
                end
            end
            local rivalEnvoys = {}
            for j = 0, 62 do
                if j ~= me and Players[j] and Players[j]:IsAlive() and Players[j]:IsMajor() and pDiplo:HasMet(j) then
                    local rTok = csInfluence:GetTokensReceived(j) or 0
                    if rTok > 0 then
                        local rCfg = PlayerConfigurations[j]
                        local rName = rCfg and cleanStr(Locale.Lookup(rCfg:GetCivilizationShortDescription())) or ("P" .. j)
                        table.insert(rivalEnvoys, rName .. ":" .. rTok)
                    end
                end
            end
            local questStr = ""
            if qMgr then
                pcall(function()
                    for q in GameInfo.Quests() do
                        if qMgr:HasActiveQuestFromPlayer(me, i, q.Index) then
                            local qName = qMgr:GetActiveQuestName(me, i, q.Index) or q.QuestType
                            questStr = cleanStr(Locale.Lookup(qName))
                            break
                        end
                    end
                end)
            end
            local levyCost = 0
            pcall(function()
                if suzID == me and pInfluence.GetLevyMilitaryCost then
                    levyCost = math.floor(pInfluence:GetLevyMilitaryCost(i) or 0)
                end
            end)
            local atWar = pDiplo:IsAtWarWith(i) and "1" or "0"
            local canSend = pInfluence:CanGiveTokensToPlayer(i) and "1" or "0"
            print("CS|" .. i .. "|" .. name .. "|" .. csType .. "|" .. envoys .. "|" .. suzID .. "|" .. suzName .. "|" .. canSend .. "|" .. questStr .. "|" .. suzBonus .. "|" .. suzEnvoys .. "|" .. table.concat(rivalEnvoys, ",") .. "|" .. levyCost .. "|" .. atWar)
        end
    end
end
print("{SENTINEL}")
""".replace("{SENTINEL}", SENTINEL)


def build_send_envoy(city_state_player_id: int) -> str:
    """Send an envoy to a city-state (InGame context)."""
    return f"""
local me = Game.GetLocalPlayer()
local pInfluence = Players[me]:GetInfluence()
if pInfluence:GetTokensToGive() <= 0 then {_bail("ERR:NO_ENVOYS|No envoy tokens available")} end
if not pInfluence:CanGiveTokensToPlayer({city_state_player_id}) then
    {_bail(f"ERR:CANNOT_SEND|Cannot send envoy to player {city_state_player_id}")}
end
local params = {{}}
params[PlayerOperations.PARAM_PLAYER_ONE] = {city_state_player_id}
params[PlayerOperations.PARAM_FLAGS] = 0
UI.RequestPlayerOperation(me, PlayerOperations.GIVE_INFLUENCE_TOKEN, params)
local cfg = PlayerConfigurations[{city_state_player_id}]
local name = cfg and Locale.Lookup(cfg:GetPlayerName()) or "Unknown"
print("OK:ENVOY_SENT|" .. name)
print("{SENTINEL}")
"""


def build_unit_upgrade_query(unit_index: int) -> str:
    """Check if a unit can upgrade and get cost/target info (InGame context)."""
    return f"""
{_lua_get_unit(unit_index)}
local info = GameInfo.Units[unit:GetType()]
local ut = info and info.UnitType or "UNKNOWN"
local params = {{}}
local canUpgrade, upgradeResult = UnitManager.CanStartCommand(unit, UnitCommandTypes.UPGRADE, params, true)
local upgCol = info.UpgradeUnitCollection
local upgradeType = ""
if upgCol and #upgCol > 0 then upgradeType = upgCol[1].UpgradeUnit or "" end
if not canUpgrade then
    local reasons = ""
    if upgradeResult then
        for _, v in pairs(upgradeResult) do
            if type(v) == "table" then
                for _, reason in pairs(v) do
                    if type(reason) == "string" then
                        local clean = reason:gsub("%[ICON_[^%]]*%]", ""):gsub("%s+", " ")
                        reasons = reasons .. (reasons ~= "" and "; " or "") .. clean
                    end
                end
            end
        end
    end
    local suffix = upgradeType ~= "" and (" -> " .. upgradeType) or ""
    local msg = ut .. suffix .. (reasons ~= "" and (" | " .. reasons) or " | cannot upgrade (missing tech, resources, gold, or no path)")
    {_bail_lua('"ERR:CANNOT_UPGRADE|" .. msg')}
end
if upgradeType == "" then {_bail_lua('"ERR:NO_UPGRADE_PATH|" .. ut .. " has no upgrade"')} end
local upInfo = GameInfo.Units[upgradeType]
local upName = upInfo and Locale.Lookup(upInfo.Name) or upgradeType
local gold = Players[me]:GetTreasury():GetGoldBalance()
local cost = 0
pcall(function() cost = unit:GetUpgradeCost() end)
print("UPGRADE|" .. ut .. "|" .. upgradeType .. "|" .. upName:gsub("|","/") .. "|" .. math.floor(cost) .. "|" .. math.floor(gold))
print("{SENTINEL}")
"""


def build_upgrade_unit(unit_index: int) -> str:
    """Execute unit upgrade (InGame context)."""
    return f"""
{_lua_get_unit(unit_index)}
local info = GameInfo.Units[unit:GetType()]
local ut = info and info.UnitType or "UNKNOWN"
local upgCol = info and info.UpgradeUnitCollection
local upType = (upgCol and #upgCol > 0) and upgCol[1].UpgradeUnit or ""
local params = {{}}
local canUpgrade, upgradeResult = UnitManager.CanStartCommand(unit, UnitCommandTypes.UPGRADE, params, true)
if not canUpgrade then
    local cost = 0
    pcall(function() cost = unit:GetUpgradeCost() end)
    local gold = Players[me]:GetTreasury():GetGoldBalance()
    local detail = ut
    if upType ~= "" then detail = detail .. " -> " .. upType end
    detail = detail .. " | cost:" .. math.floor(cost) .. "g have:" .. math.floor(gold) .. "g"
    if upgradeResult then
        for _, v in pairs(upgradeResult) do
            if type(v) == "table" then
                for _, reason in pairs(v) do
                    if type(reason) == "string" then
                        local clean = reason:gsub("%[ICON_[^%]]*%]", ""):gsub("%s+", " ")
                        detail = detail .. " | " .. clean
                    end
                end
            end
        end
    end
    {_bail_lua('"ERR:CANNOT_UPGRADE|" .. detail')}
end
if upType == "" then upType = "UNKNOWN" end
UnitManager.RequestCommand(unit, UnitCommandTypes.UPGRADE, params)
print("OK:UPGRADED|" .. ut .. " -> " .. upType)
print("{SENTINEL}")
"""


def build_dedications_query() -> str:
    """Read current era age, available dedications, and active ones."""
    return """
local me = Game.GetLocalPlayer()
local pEras = Game.GetEras()
local age = "Normal"
if pEras:HasHeroicGoldenAge(me) then age = "Heroic"
elseif pEras:HasGoldenAge(me) then age = "Golden"
elseif pEras:HasDarkAge(me) then age = "Dark" end
local era = pEras:GetCurrentEra()
local darkT = pEras:GetPlayerDarkAgeThreshold(me) or 0
local goldT = pEras:GetPlayerGoldenAgeThreshold(me) or 0
local allowed = pEras:GetPlayerNumAllowedCommemorations(me)
local score = pEras:GetPlayerCurrentScore(me)
local nextCountdown = -1
pcall(function()
    local cd = pEras:GetNextEraCountdown()
    if cd and cd >= 0 then nextCountdown = cd + 1 end
end)
print("STATUS|" .. age .. "|" .. era .. "|" .. score .. "|" .. darkT .. "|" .. goldT .. "|" .. allowed .. "|" .. nextCountdown)
-- Active commemorations
local active = pEras:GetPlayerActiveCommemorations(me)
if active then
    for _, a in ipairs(active) do
        local row = GameInfo.CommemorationTypes[a]
        if row then print("ACTIVE|" .. row.CommemorationType) end
    end
end
-- Available choices
local choices = pEras:GetPlayerCommemorateChoices(me)
if choices then
    for _, idx in ipairs(choices) do
        local row = GameInfo.CommemorationTypes[idx]
        if row then
            local norm = row.NormalAgeBonusDescription and Locale.Lookup(row.NormalAgeBonusDescription):gsub("|", "/"):gsub("[\\r\\n]+", " ") or ""
            local gold = row.GoldenAgeBonusDescription and Locale.Lookup(row.GoldenAgeBonusDescription):gsub("|", "/"):gsub("[\\r\\n]+", " ") or ""
            local dark = row.DarkAgeBonusDescription and Locale.Lookup(row.DarkAgeBonusDescription):gsub("|", "/"):gsub("[\\r\\n]+", " ") or ""
            if dark == "" then dark = norm end
            print("CHOICE|" .. idx .. "|" .. row.CommemorationType .. "|" .. norm .. "|" .. gold .. "|" .. dark)
        end
    end
end
print("{SENTINEL}")
""".replace("{SENTINEL}", SENTINEL)


def build_choose_dedication(dedication_index: int) -> str:
    """Select a dedication/commemoration by its index."""
    return f"""
local me = Game.GetLocalPlayer()
local pEras = Game.GetEras()
local allowed = pEras:GetPlayerNumAllowedCommemorations(me)
if allowed <= 0 then {_bail("ERR:NO_DEDICATION_NEEDED|No dedication selection required (already chosen or not available)")} end
local row = GameInfo.CommemorationTypes[{dedication_index}]
if not row then {_bail(f"ERR:INVALID_INDEX|Dedication index {dedication_index} not found")} end
local params = {{}}
params[PlayerOperations.PARAM_COMMEMORATION_TYPE] = {dedication_index}
UI.RequestPlayerOperation(me, PlayerOperations.COMMEMORATE, params)
print("OK:DEDICATION_CHOSEN|" .. row.CommemorationType)
print("{SENTINEL}")
"""


def build_available_governments_query() -> str:
    """List unlocked governments with slots, inherent/legacy bonuses, tier, and anarchy turns (InGame context)."""
    return """
local me = Game.GetLocalPlayer()
local pCulture = Players[me]:GetCulture()
local curGov = pCulture:GetCurrentGovernment()
local function cleanStr(s)
    if not s then return "" end
    local out = tostring(s):gsub("|", "/"):gsub("[\\r\\n]+", " ")
    return out
end
for row in GameInfo.Governments() do
    local unlocked = false
    pcall(function() unlocked = pCulture:IsGovernmentUnlocked(row.Hash) or pCulture:IsGovernmentUnlocked(row.Index) end)
    if unlocked then
        local isCurrent = (row.Index == curGov)
        local slots = {}
        for slotRow in GameInfo.Government_SlotCounts() do
            if slotRow.GovernmentType == row.GovernmentType then
                for i = 1, slotRow.NumSlots do
                    table.insert(slots, slotRow.GovernmentSlotType)
                end
            end
        end
        local slotStr = table.concat(slots, ",")
        local name = cleanStr(Locale.Lookup(row.Name))
        local inhBonus = row.InherentBonusDesc and cleanStr(Locale.Lookup(row.InherentBonusDesc)) or ""
        local accBonus = ""
        if row.AccumulatedBonusShortDesc then
            accBonus = cleanStr(Locale.Lookup(row.AccumulatedBonusShortDesc))
        elseif row.AccumulatedBonusDesc then
            accBonus = cleanStr(Locale.Lookup(row.AccumulatedBonusDesc))
        end
        local anarchy = 0
        if not isCurrent then
            pcall(function() anarchy = pCulture:GetAnarchyTurns(row.Index) or 0 end)
        end
        local tier = row.Tier or ""
        local tag = isCurrent and "CURRENT" or "AVAILABLE"
        print("GOV|" .. row.GovernmentType .. "|" .. row.Index .. "|" .. tag .. "|" .. name .. "|" .. slotStr .. "|" .. inhBonus .. "|" .. accBonus .. "|" .. tier .. "|" .. anarchy)
    end
end
print("{SENTINEL}")
""".replace("{SENTINEL}", SENTINEL)


def parse_available_governments_response(lines: list[str]) -> list[GovernmentOption]:
    """Parse GOV| lines from build_available_governments_query."""
    govs: list[GovernmentOption] = []
    for line in lines:
        if not line.startswith("GOV|"):
            continue
        parts = line.split("|")
        if len(parts) < 6:
            continue
        slots = [s for s in parts[5].split(",") if s]
        govs.append(
            GovernmentOption(
                government_type=parts[1],
                index=int(parts[2]),
                is_current=parts[3] == "CURRENT",
                name=parts[4],
                slots=slots,
                inherent_bonus=parts[6] if len(parts) > 6 else "",
                accumulated_bonus=parts[7] if len(parts) > 7 else "",
                tier=parts[8] if len(parts) > 8 else "",
                anarchy_turns=int(parts[9]) if len(parts) > 9 and parts[9] else 0,
            )
        )
    return govs


def build_change_government(gov_type: str) -> str:
    """Switch government type (InGame context)."""
    return f"""
local me = Game.GetLocalPlayer()
local pCulture = Players[me]:GetCulture()
local row = GameInfo.Governments["{gov_type}"]
if row == nil then {_bail(f"ERR:GOV_NOT_FOUND|{gov_type}")} end
if not pCulture:IsGovernmentUnlocked(row.Index) then {_bail(f"ERR:GOV_LOCKED|{gov_type} is not unlocked")} end
if row.Index == pCulture:GetCurrentGovernment() then {_bail(f"ERR:ALREADY_CURRENT|{gov_type} is already your government")} end
pCulture:SetGovernmentChangeConsidered(true)
pCulture:RequestChangeGovernment(row.Index)
print("OK:GOVERNMENT_CHANGED|{gov_type}|" .. Locale.Lookup(row.Name))
print("{SENTINEL}")
"""


def parse_policies_response(lines: list[str]) -> GovernmentStatus:
    """Parse GOV|, SLOT|, AVAIL| lines from build_policies_query."""
    gov_name = "None"
    gov_type = "NONE"
    inherent_bonus = ""
    accumulated_bonus = ""
    policy_change_free = False
    unlock_policies_cost = 0
    policy_change_made = False
    government_change_made = False
    can_change_government = False
    slots: list[PolicySlot] = []
    available: list[PolicyInfo] = []

    for line in lines:
        if line.startswith("GOV|"):
            parts = line.split("|")
            if len(parts) >= 4:
                gov_type = parts[1]
                gov_name = parts[2]
                if len(parts) > 4:
                    inherent_bonus = parts[4]
                if len(parts) > 5:
                    accumulated_bonus = parts[5]
                if len(parts) > 6:
                    policy_change_free = parts[6] == "1"
                if len(parts) > 7 and parts[7]:
                    unlock_policies_cost = int(parts[7])
                if len(parts) > 8:
                    policy_change_made = parts[8] == "1"
                if len(parts) > 9:
                    government_change_made = parts[9] == "1"
                if len(parts) > 10:
                    can_change_government = parts[10] == "1"
        elif line.startswith("SLOT|"):
            parts = line.split("|")
            if len(parts) >= 5:
                policy_type = None if parts[3] == "NONE" else parts[3]
                policy_name = None if parts[4] == "Empty" else parts[4]
                slots.append(
                    PolicySlot(
                        slot_index=int(parts[1]),
                        slot_type=parts[2],
                        current_policy=policy_type,
                        current_policy_name=policy_name,
                        description=parts[5] if len(parts) > 5 else "",
                    )
                )
        elif line.startswith("AVAIL|"):
            parts = line.split("|")
            if len(parts) >= 5:
                available.append(
                    PolicyInfo(
                        policy_type=parts[1],
                        name=parts[2],
                        description=parts[3],
                        slot_type=parts[4],
                        is_slotted=(parts[5] == "1") if len(parts) > 5 else False,
                    )
                )

    return GovernmentStatus(
        government_name=gov_name,
        government_type=gov_type,
        slots=slots,
        available_policies=available,
        inherent_bonus=inherent_bonus,
        accumulated_bonus=accumulated_bonus,
        policy_change_free=policy_change_free,
        unlock_policies_cost=unlock_policies_cost,
        policy_change_made=policy_change_made,
        government_change_made=government_change_made,
        can_change_government=can_change_government,
    )


def parse_governors_response(lines: list[str]) -> GovernorStatus:
    """Parse STATUS|, APPOINTED|, GOV_PROMO|, AVAILABLE| lines from build_governors_query."""
    pts_avail = 0
    pts_spent = 0
    can_appoint = False
    joined_secret_society: str | None = None
    appointed: list[AppointedGovernor] = []
    available: list[GovernorInfo] = []
    # Collect promotions keyed by governor_type, then attach after
    promos_by_gov: dict[str, list[GovernorPromotion]] = {}
    owned_promos_by_gov: dict[str, list[GovernorPromotion]] = {}

    for line in lines:
        if line.startswith("STATUS|"):
            parts = line.split("|")
            if len(parts) >= 4:
                pts_total = int(parts[1])
                pts_spent = int(parts[2])
                pts_avail = pts_total - pts_spent
                can_appoint = parts[3] == "1"
                if len(parts) >= 5 and parts[4].strip():
                    joined_secret_society = parts[4].strip()
        elif line.startswith("APPOINTED|"):
            parts = line.split("|")
            if len(parts) >= 7:
                appointed.append(
                    AppointedGovernor(
                        governor_type=parts[1],
                        name=parts[2],
                        assigned_city_id=int(parts[4]),
                        assigned_city_name=parts[5],
                        is_established=parts[6] == "1",
                        turns_to_establish=int(parts[7]) if len(parts) >= 8 else 0,
                        is_secret_society=len(parts) >= 9 and parts[8] == "1",
                    )
                )
        elif line.startswith(("GOV_PROMO|", "GOV_OWNED_PROMO|")):
            is_owned = line.startswith("GOV_OWNED_PROMO|")
            parts = line.split("|")
            if len(parts) >= 5:
                gov_type = parts[1]
                promo_obj = GovernorPromotion(
                    promotion_type=parts[2],
                    name=parts[3],
                    description=parts[4],
                    level=int(parts[5]) if len(parts) > 5 and parts[5] else 0,
                    column=int(parts[6]) if len(parts) > 6 and parts[6] else 0,
                    prereqs=[p for p in parts[7].split(",") if p] if len(parts) > 7 and parts[7] else [],
                    era_required=parts[8] if len(parts) > 8 else "",
                )
                if is_owned:
                    owned_promos_by_gov.setdefault(gov_type, []).append(promo_obj)
                else:
                    promos_by_gov.setdefault(gov_type, []).append(promo_obj)
        elif line.startswith("AVAILABLE|"):
            parts = line.split("|")
            if len(parts) >= 4:
                available.append(
                    GovernorInfo(
                        governor_type=parts[1],
                        name=parts[2],
                        title=parts[3],
                        description=parts[4] if len(parts) > 4 else "",
                        is_secret_society=len(parts) >= 6 and parts[5] == "1",
                    )
                )

    # Attach promotions to their governors
    for gov in appointed:
        gov.available_promotions = promos_by_gov.get(gov.governor_type, [])
        gov.owned_promotions = owned_promos_by_gov.get(gov.governor_type, [])

    # Attach promotions to available governors, split out base ability
    for gov in available:
        all_promos = promos_by_gov.get(gov.governor_type, [])
        for p in all_promos:
            if p.level == 0:
                gov.base_ability = p.name
                gov.base_ability_desc = p.description
            else:
                gov.promotions.append(p)

    return GovernorStatus(
        points_available=pts_avail,
        points_spent=pts_spent,
        can_appoint=can_appoint,
        appointed=appointed,
        available_to_appoint=available,
        joined_secret_society=joined_secret_society,
    )


def parse_unit_promotions_response(lines: list[str]) -> UnitPromotionStatus:
    """Parse UNIT|, XP|, and PROMO| lines from build_unit_promotions_query."""
    unit_id = 0
    unit_index = 0
    unit_type = "UNKNOWN"
    promotions: list[PromotionOption] = []
    xp = 0
    xp_needed = 0
    promotion_count = 0

    for line in lines:
        if line.startswith("ERR:"):
            raise ValueError(line[4:])
        if line.startswith("UNIT|"):
            parts = line.split("|")
            if len(parts) >= 4:
                unit_id = int(parts[1])
                unit_index = int(parts[2])
                unit_type = parts[3]
        elif line.startswith("XP|"):
            parts = line.split("|")
            if len(parts) >= 4:
                xp = _int(parts[1])
                xp_needed = _int(parts[2])
                promotion_count = int(parts[3])
        elif line.startswith("PROMO|"):
            parts = line.split("|")
            if len(parts) >= 4:
                promotions.append(
                    PromotionOption(
                        promotion_type=parts[1],
                        name=parts[2],
                        description=parts[3],
                    )
                )

    return UnitPromotionStatus(
        unit_id=unit_id,
        unit_index=unit_index,
        unit_type=unit_type,
        promotions=promotions,
        xp=xp,
        xp_needed=xp_needed,
        promotion_count=promotion_count,
    )


def parse_city_states_response(lines: list[str]) -> EnvoyStatus:
    """Parse TOKENS| and CS| lines from build_city_states_query."""
    tokens = 0
    inf_pts = 0.0
    inf_pt = 0.0
    inf_thresh = 0
    city_states: list[CityStateInfo] = []
    free_cities: list[FreeCityInfo] = []

    for line in lines:
        if line.startswith("TOKENS|"):
            p = line.split("|")
            tokens = int(p[1])
            if len(p) >= 5:
                try:
                    inf_pts = float(p[2])
                    inf_pt = float(p[3])
                    inf_thresh = int(float(p[4]))
                except ValueError:
                    pass
        elif line.startswith("FREE_CITY|"):
            parts = line.split("|")
            if len(parts) >= 5:
                try:
                    free_cities.append(
                        FreeCityInfo(
                            name=parts[1],
                            x=int(parts[2]),
                            y=int(parts[3]),
                            population=int(parts[4]),
                        )
                    )
                except ValueError:
                    pass
        elif line.startswith("CS|"):
            parts = line.split("|")
            if len(parts) >= 8:
                city_states.append(
                    CityStateInfo(
                        player_id=int(parts[1]),
                        name=parts[2],
                        city_state_type=parts[3],
                        envoys_sent=int(parts[4]),
                        suzerain_id=int(parts[5]),
                        suzerain_name=parts[6],
                        can_send_envoy=parts[7] == "1",
                        quest=parts[8] if len(parts) > 8 else "",
                        suzerain_bonus=parts[9] if len(parts) > 9 else "",
                        suzerain_envoys=int(parts[10]) if len(parts) > 10 and parts[10].isdigit() else 0,
                        rival_envoys=[r for r in parts[11].split(",") if r] if len(parts) > 11 and parts[11] else [],
                        levy_cost=int(parts[12]) if len(parts) > 12 and parts[12].isdigit() else 0,
                        at_war=len(parts) > 13 and parts[13] == "1",
                    )
                )

    return EnvoyStatus(
        tokens_available=tokens,
        city_states=city_states,
        influence_points=inf_pts,
        influence_per_turn=inf_pt,
        influence_threshold=inf_thresh,
        free_cities=free_cities,
    )


def parse_dedications_response(lines: list[str]) -> DedicationStatus:
    """Parse STATUS|, ACTIVE|, and CHOICE| lines from build_dedications_query."""
    age_type = "Normal"
    era = 0
    era_score = 0
    dark_threshold = 0
    golden_threshold = 0
    selections_allowed = 0
    turns_until_next_era = -1
    active: list[str] = []
    choices: list[DedicationChoice] = []

    for line in lines:
        if line.startswith("STATUS|"):
            parts = line.split("|")
            if len(parts) >= 7:
                age_type = parts[1]
                era = int(parts[2])
                era_score = int(parts[3])
                dark_threshold = int(parts[4])
                golden_threshold = int(parts[5])
                selections_allowed = int(parts[6])
                if len(parts) >= 8 and parts[7]:
                    try:
                        turns_until_next_era = int(parts[7])
                    except ValueError:
                        pass
        elif line.startswith("ACTIVE|"):
            active.append(line.split("|", 1)[1])
        elif line.startswith("CHOICE|"):
            parts = line.split("|", 5)
            if len(parts) >= 6:
                choices.append(
                    DedicationChoice(
                        index=int(parts[1]),
                        name=parts[2],
                        normal_desc=parts[3],
                        golden_desc=parts[4],
                        dark_desc=parts[5],
                    )
                )

    return DedicationStatus(
        age_type=age_type,
        era=era,
        era_score=era_score,
        dark_threshold=dark_threshold,
        golden_threshold=golden_threshold,
        selections_allowed=selections_allowed,
        active=active,
        choices=choices,
        turns_until_next_era=turns_until_next_era,
    )
