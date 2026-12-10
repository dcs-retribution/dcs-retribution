-- Integrated stub-DCS harness for generated reporting metadata and both runtimes.
-- Usage: lua harness.lua <generated-metadata.lua> <reporting.lua> <kicas.lua>
local metadata_path = assert(arg[1])
local reporting_path = assert(arg[2])
local kicas_path = assert(arg[3])

env = { info=function() end }
dofile(metadata_path)
local unit_registry = {}
local menus = {}
local submenu_children = {}
local pushed = {}
local flags = {}
local messages = {}
local now = 100
local detected_targets = {}
Controller = { Detection = { VISUAL=1, OPTIC=2, RADAR=3, IRST=4 } }
local function unit(name, id, player, point)
    local u = { _name = name, _id = id, _player = player, _point = point or {x=1000,y=0,z=1000}, _exists=true }
    function u:isExist() return self._exists end
    function u:getName() return self._name end
    function u:getID() return self._id end
    function u:getPoint() return self._point end
    function u:getPlayerName() return self._player end
    function u:getRadar() return false, nil end
    function u:getController()
        return {
            pushTask = function(_, task) pushed[#pushed+1] = {name=self._name, task=task} end,
            getDetectedTargets = function() return detected_targets end,
        }
    end
    unit_registry[name] = u
    return u
end

unit("Recon KICAS-1", 1, "Pilot", {x=1100,y=100,z=1000})
unit("Recon KICAS-2", 2, nil, {x=1200,y=100,z=1000})
unit("AAA observed", 101)
unit("SAM observed", 102)
unit("Armor observed", 103)
unit("Building observed", 104)
unit("AAA sibling unseen", 105, nil, {x=40000,y=0,z=40000})
unit("Unknown contact", 106, nil, {x=50000,y=0,z=50000})

Unit = { getByName = function(name) return unit_registry[name] end }
world = { event={S_EVENT_TAKEOFF=3}, addEventHandler=function(handler) _event_handler=handler end }
land = { isVisible=function() return true end }
timer = { getTime=function() return now end }
missionCommands = {
    addSubMenuForGroup=function(group, label)
        local token = "root-"..group.."-"..label
        submenu_children[token] = submenu_children[token] or {}
        return token
    end,
    addCommandForGroup=function(group, label, path, fn)
        local token = "cmd-"..group.."-"..label.."-"..tostring(#menus+1)
        menus[token] = {group=group,label=label,fn=fn}
        if submenu_children[path] then submenu_children[path][#submenu_children[path]+1]=token end
        return token
    end,
    removeItemForGroup=function(group, token)
        -- DCS removes exactly the item at this path; removing a submenu
        -- removes everything registered under it.
        for _, child in ipairs(submenu_children[token] or {}) do menus[child]=nil end
        submenu_children[token] = nil
        menus[token] = nil
    end,
}
trigger={action={setUserFlag=function(name,value) flags[name]=value end}}
mist={Logger={new=function() return {info=function() end,warn=function() end} end},
    scheduleFunction=function() end, message={add=function(msg) messages[#messages+1]=msg end}}
recon_kicas_audio={play=function() end}
dead_events, crash_events, unit_lost_events, kill_events = {}, {}, {}, {}

-- Assert the generator's metadata shape before loading the runtimes: both
-- scripts convert the LuaData-injected strings to numbers in place.
local root=dcsRetribution.ReconReporting
local site_by_uuid={}
for _, site in pairs(root.Sites) do site_by_uuid[site.uuid]=site end
local known_site=assert(site_by_uuid["11111111-1111-1111-1111-111111111111"])
local unknown_site=assert(site_by_uuid["22222222-2222-2222-2222-222222222222"])
local flight=assert(root.Flights[1],"generated KICAS flight metadata missing")
assert(flight.groupId=="41" and flight.name=="KICAS 1" and flight.role=="KICAS")
assert(flight.units[1].name=="Recon KICAS-1" and flight.units[1].client=="true")
local function metadata_for(site, name)
    for _, entry in pairs(site.units) do if entry.name==name then return entry end end
    return nil
end
assert(type(known_site.uuid)=="string" and known_site.x=="1000" and known_site.z=="1000")
assert(metadata_for(known_site,"AAA observed").id=="1101")
assert(metadata_for(known_site,"AAA observed").unitId=="101")
assert(metadata_for(known_site,"AAA sibling unseen").threatClass=="aaa")
assert(metadata_for(unknown_site,"Unknown contact").threatClass=="aaa")
assert(metadata_for(unknown_site,"Unknown contact").type=="AAA-hidden-type")
dofile(reporting_path)
assert(type(recon_reporting)=="table")
dofile(kicas_path)
assert(type(kicas)=="table" and type(recon_reporting._callbacks.on_report_submitted)=="function")
assert(kicas._unit_threat["AAA observed"]=="AAA")
assert(kicas._unit_threat["SAM observed"]=="SAM")
assert(kicas._unit_threat["Armor observed"]=="ARMOR")
assert(kicas._unit_threat["Building observed"]==nil)
assert(kicas._unit_ids["AAA observed"]==101)

local function labels(group)
    local out={}
    for _, item in pairs(menus) do if item.group==group then out[#out+1]=item.label end end
    table.sort(out)
    return out
end
local function click(group, fragment)
    for _, item in pairs(menus) do
        if item.group==group and string.find(item.label,fragment,1,true) then item.fn(); return item.label end
    end
    return nil
end

-- The production generator supplies both sites and their positions; no metadata
-- is patched in the harness. Player visuals report only site one, and the AI
-- detection is enabled later for the actual unknown-identification scenario.
local player=unit_registry["Recon KICAS-1"]
for _, name in ipairs({"AAA observed","SAM observed","Armor observed","Building observed"}) do
    unit_registry[name]._point={x=1100,y=0,z=1000}
end
local site_unknown=unknown_site
-- AI detection supplies an eligible AAA contact without identifying its type.
-- This is the observed-target `type=false` path, not an untyped fixture unit.
detected_targets={{object=unit_registry["Unknown contact"],distance=true,type=false}}
player._player="Pilot"
recon_reporting.poll()
local initial_labels=labels(41)
local unknown_label_seen=false
for _, label in ipairs(initial_labels) do
    if label=="Report contact: 1 unknown" then unknown_label_seen=true end
end
assert(unknown_label_seen,"unknown contact label leaked or missing")
assert(kicas._flights[41].clearances[site_unknown.uuid]==nil)
-- Submit each real contact through its actual F10 command callback.
assert(click(41,"AAA-type")~=nil,"known contact menu missing")
assert(kicas._flights[41].clearances[known_site.uuid]=="unanswered")
local observed=kicas._flights[41].reported_units[known_site.uuid]
assert(observed["AAA observed"] and observed["SAM observed"] and observed["Armor observed"])
assert(observed["Building observed"]==nil and observed["AAA sibling unseen"]==nil)
assert(click(41,"Report contact: 1 unknown")~=nil,"unknown report command missing")
assert(kicas._flights[41].reported_units[site_unknown.uuid]["Unknown contact"]==nil,
    "unidentified contact leaked into wingman targets")
local exported=recon_reporting.export()
local unknown_report
for _, report in pairs(exported.reports) do if report.site==site_unknown.uuid then unknown_report=report end end
assert(unknown_report and #unknown_report.units==1)
assert(unknown_report.units[1].type=="unknown")
-- An unidentified report never offers clearance or engage entries: wingmen
-- engage only identified threats, so unknown labels cannot leak real types.
assert(click(41,"..222222")==nil,"unidentified report offered a strike menu")
assert(click(41,"UNSAFE - hold fire ..111111")~=nil)
assert(#pushed==0,"UNSAFE issued attack")
assert(click(41,"SAFE - cleared to attack ..111111")~=nil)
assert(#pushed==0,"SAFE alone issued attack")
assert(click(41,"Engage AAA")~=nil)
assert(#pushed==1 and pushed[1].name=="Recon KICAS-2")
assert(pushed[1].task.params.task.params.unitId==101)
assert(pushed[1].task.params.task.params.unitId~=metadata_for(known_site,"AAA observed").id)
local attack_flag=pushed[1].task.params.stopCondition.userFlag
assert(type(attack_flag)=="string" and attack_flag~="")
local before=#pushed
kicas.on_engage_pressed(41,known_site.uuid,"AAA sibling unseen")
assert(#pushed==before,"direct attack on unobserved sibling was accepted")
assert(kicas._unit_sites["AAA sibling unseen"]==known_site.uuid)
assert(click(41,"Recall wingmen")~=nil)
assert(flags[attack_flag]==true,"recall did not set the script-owned stop flag")
assert(kicas._flights[41].attack==nil)
assert(#pushed==before,"recall polling replayed an attack")

print("RECON-KICAS-INTEGRATED-OK")
