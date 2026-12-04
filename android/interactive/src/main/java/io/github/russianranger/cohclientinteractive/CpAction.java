package io.github.russianranger.cohclientinteractive;

import java.util.*;

/**
 * ConsolePort controller layer: what one button, modifier set or ring slice does.
 *
 * Three kinds. COMMAND is a game slash command; the app never types it, it presses a spare
 * key chord that the generated bind file (CpBindFile) binds to the command. RING opens one of
 * the scheme's radial menus, drawn and run by the app (CpInput, CpHudView). NATIVE is an output
 * the existing ControllerBridge already has: a mouse button, Escape, Tab, the wheel, or one of
 * the activity's commands (Enter, the two keyboard dialogs, the options menu); and LookToggle
 * (0.13.100), which CpInput keeps to itself: mouse look or the free cursor on the right stick.
 *
 * Ids are the stable strings saved in consoleport.json. Fixed ids name the built-in actions;
 * five families carry a value: slot:N, altslot:N, alt2slot:N (N 1-10, the game's own power
 * tray slots, so a default scheme works for every hero), power:NAME and insp:NAME (a power or
 * an inspiration by its display name), and ring:ID. No Android classes: desktop tests run this.
 */
public final class CpAction {
    public enum Kind {COMMAND, RING, NATIVE}
    // Colours from the approved mockup (integrations/consoleport/reference).
    static final int MOVE=0xff0b7285,TARGET=0xff5c677d,ALLY=0xff2b8a3e,WINDOW=0xff3b5bdb,PET=0xff7048e8,RING_COLOR=0xff8d6e1f,
            NATIVE_COLOR=0xff495057,POWER=0xffc2255c,TRAY1=0xff1c7ed6,TRAY2=0xffe8590c,TRAY3=0xff7048e8;
    /** Display names longer than this are refused (the game's own names are shorter). */
    static final int NAME_MAX=40;
    /** The NATIVE target CpInput handles itself (it never reaches the bridge). */
    static final String LOOK_TOGGLE="LookToggle";

    public final String id,label,icon,group;
    public final int color;
    public final Kind kind;
    /** COMMAND: the bind command. RING: the ring id. NATIVE: the ControllerInput action. */
    public final String target;
    /** COMMAND: keep the bind key down while the button is held ("+" commands such as jump). */
    public final boolean hold;
    /** Non-empty when the command needs a client patch that is not in stock City of Heroes. */
    public final String needs;

    private CpAction(String id,String label,String icon,String group,int color,Kind kind,String target,boolean hold,String needs){
        this.id=id;this.label=label;this.icon=icon;this.group=group;this.color=color;this.kind=kind;this.target=target;this.hold=hold;this.needs=needs;
    }
    private static CpAction command(String id,String label,String icon,String group,int color,String command){return new CpAction(id,label,icon,group,color,Kind.COMMAND,command,command.startsWith("+")&&!command.startsWith("++"),"");}

    private static final Map<String,CpAction> BUILT_IN=new LinkedHashMap<>();
    private static void add(CpAction action){if(BUILT_IN.put(action.id,action)!=null)throw new IllegalStateException(action.id);}
    /** Small inspirations by display name (inspexec_name matches display names exactly, ignoring case). */
    static final List<String> SMALL_INSPIRATIONS=Collections.unmodifiableList(Arrays.asList(
            "Respite","Catch a Breath","Luck","Enrage","Insight","Sturdy","Break Free","Awaken"));
    private static final int[] INSPIRATION_COLORS={0xff2f9e44,0xff1c7ed6,0xff1098ad,0xffe03131,0xfff59f00,0xffe8590c,0xff9c36b5,0xff868e96};
    /** Icons for well-known pool and travel powers; any other power shows a star. */
    private static final Map<String,String> POWER_ICONS=new HashMap<>();
    /** Ring ids of the scheme (CpScheme keeps their names and slices). */
    static final List<String> RINGS=Collections.unmodifiableList(Arrays.asList("travel","insp","pets","windows"));
    static final Map<String,String> RING_NAMES;
    static {
        // Movement and interaction.
        add(command("jump","Jump","jump","Movement",MOVE,"+up"));
        add(command("autorun","Autorun","autorun","Movement",MOVE,"++autorun"));
        add(command("follow","Follow target","follow","Movement",MOVE,"follow"));
        add(new CpAction("interact","Interact (talk, use, enter)","hand","Movement",MOVE,Kind.COMMAND,"interact_nearest",false,"client patch 0139 (interact_nearest)"));
        add(command("camreset","Reset camera","aim","Movement",MOVE,"camreset"));
        // Targeting: stock commands, no pointer needed.
        add(command("target_enemy_next","Next enemy","next","Targeting",TARGET,"target_enemy_next"));
        add(command("target_enemy_prev","Previous enemy","prev","Targeting",TARGET,"target_enemy_prev"));
        add(command("target_enemy_near","Nearest enemy","near","Targeting",TARGET,"target_enemy_near"));
        add(command("target_friend_next","Next ally","next","Targeting",ALLY,"target_friend_next"));
        add(command("target_friend_prev","Previous ally","prev","Targeting",ALLY,"target_friend_prev"));
        add(command("target_friend_near","Nearest ally","near","Targeting",ALLY,"target_friend_near"));
        add(command("unselect","Clear target","clear","Targeting",TARGET,"unselect"));
        add(command("assist","Assist (target your target's target)","assist","Targeting",TARGET,"assist"));
        // Windows: names checked against s_aUserWindows in Game/src/UI/uiWindows.c ("powers" is the tray; the power list is "powerlist").
        String[][] windows={{"map","Map","map"},{"powerlist","Powers","star"},{"enhancements","Enhancements","hex"},{"salvage","Salvage","box"},
                {"recipes","Recipes","scroll"},{"contacts","Contacts","person"},{"badge","Badges","badge"},{"options","Options","gear"},
                {"inspirations","Inspirations","insp"},{"team","Team","person"}};
        for(String[] w:windows)add(command("window:"+w[0],w[1]+" window",w[2],"Windows",WINDOW,"toggle "+w[0]));
        // Pets and bots: petcom_all with the English command parameters.
        String[][] pets={{"attack","Attack","sword"},{"follow","Follow","follow"},{"goto","Go to","pin"},{"stay","Stay","stop"},
                {"aggressive","Aggressive","burst"},{"defensive","Defensive","shield"},{"passive","Passive","passive"},{"dismiss","Dismiss","dismiss"}};
        for(String[] p:pets)add(command("pet:"+p[0],"Pets: "+p[1],p[2],"Pets and bots",PET,"petcom_all "+p[0]));
        // Outputs the bridge already has.
        String[][] natives={{"MouseLeft","Left click","hand"},{"MouseRight","Right click / turn view","hand"},{"Escape","Escape (close, clear)","dismiss"},
                {"Tab","Tab (next target)","next"},{"SendEnter","Enter","scroll"},
                {"ChatEntry","Keyboard: chat line or /command","keyboard"},{"TextEntry","Keyboard: type into the selected field","keyboard"},
                {"ClientMenu","Options menu","gear"},{"WheelUp","Wheel up (zoom in)","near"},{"WheelDown","Wheel down (zoom out)","near"},
                // Owner, 2026-12-03: "a way to alternate the cursor from a mouselook mode and a free cursor mode".
                {LOOK_TOGGLE,"Right stick: mouse look / free cursor","look"}};
        for(String[] n:natives)add(new CpAction("native:"+n[0],n[1],n[2],"Controller and mouse",NATIVE_COLOR,Kind.NATIVE,n[0],false,""));
        String[][] icons={{"Sprint","sprint"},{"Super Speed","speed"},{"Fly","fly"},{"Super Jump","sjump"},{"Long Range Teleport","tele"},
                {"Ouroboros Portal","portal"},{"Mission Transporter","door"},{"Base Transporter","base"},{"Hasten","hasten"},{"Rest","rest"},
                {"Aid Self","aid"},{"Tough","shield"},{"Weave","weave"},{"Combat Jumping","cj"},{"Brawl","fist"},{"Hover","fly"},
                {"Teleport","tele"},{"Ninja Run","sprint"},{"Beast Run","sprint"},{"Athletic Run","sprint"}};
        for(String[] i:icons)POWER_ICONS.put(i[0].toLowerCase(Locale.ROOT),i[1]);
        Map<String,String> names=new LinkedHashMap<>();
        names.put("travel","Travel");names.put("insp","Inspirations");names.put("pets","Pets and bots");names.put("windows","Windows");
        RING_NAMES=Collections.unmodifiableMap(names);
    }
    private CpAction(){throw new AssertionError();}

    /** null when a power or inspiration name can be used as typed, else what is wrong. */
    public static String nameProblem(String name){
        if(name==null||name.isEmpty()||name.length()>NAME_MAX)return "A name needs 1 to "+NAME_MAX+" characters.";
        for(int i=0;i<name.length();i++){char c=name.charAt(i);
            if(!(c>='A'&&c<='Z'||c>='a'&&c<='z'||c>='0'&&c<='9'||" '-:.!&".indexOf(c)>=0))return "A name can hold letters, digits, spaces and ' - : . ! &.";}
        if(name.charAt(0)==' '||name.charAt(name.length()-1)==' '||name.contains("  "))return "A name cannot start or end with a space, or hold two spaces in a row.";
        return null;
    }
    /** The action for an id, or null when the id is unknown or its value is refused. */
    public static CpAction find(String id){
        if(id==null)return null;
        CpAction fixed=BUILT_IN.get(id);
        if(fixed!=null)return fixed;
        int colon=id.indexOf(':');
        if(colon<0)return null;
        String family=id.substring(0,colon),value=id.substring(colon+1);
        switch(family){
            case "slot":case "altslot":case "alt2slot":{
                if(!value.matches("[1-9]|10"))return null;
                int kind=family.equals("slot")?0:family.equals("altslot")?1:2;
                String[] trays={"First tray","Second tray","Third tray"};int[] colors={TRAY1,TRAY2,TRAY3};
                return new CpAction(id,trays[kind]+" · slot "+value,"slot","Power trays",colors[kind],Kind.COMMAND,"powexec_"+family+" "+value,false,"");
            }
            case "power":{
                if(nameProblem(value)!=null)return null;
                String icon=POWER_ICONS.getOrDefault(value.toLowerCase(Locale.ROOT),"star");
                return new CpAction(id,value,icon,"Powers by name",POWER,Kind.COMMAND,"powexec_name "+value,false,"");
            }
            case "insp":{
                if(nameProblem(value)!=null)return null;
                int index=-1;for(int i=0;i<SMALL_INSPIRATIONS.size();i++)if(SMALL_INSPIRATIONS.get(i).equalsIgnoreCase(value))index=i;
                return new CpAction(id,value,"insp","Inspirations",index<0?INSPIRATION_COLORS[0]:INSPIRATION_COLORS[index],Kind.COMMAND,"inspexec_name "+value,false,"");
            }
            case "ring":{
                if(!RINGS.contains(value))return null;
                return new CpAction(id,RING_NAMES.get(value)+" ring","wheel","Rings",RING_COLOR,Kind.RING,value,false,"");
            }
            default:return null;
        }
    }
    public static boolean valid(String id){return find(id)!=null;}
    /** Every action the editor offers, in its order: rings, trays, built-ins, inspirations; powers by name are added per scheme. */
    public static List<CpAction> catalog(){
        List<CpAction> list=new ArrayList<>();
        for(String ring:RINGS)list.add(find("ring:"+ring));
        for(String family:Arrays.asList("slot","altslot","alt2slot"))for(int i=1;i<=10;i++)list.add(find(family+":"+i));
        list.addAll(BUILT_IN.values());
        for(String name:SMALL_INSPIRATIONS)list.add(find("insp:"+name));
        return list;
    }
    /** 0, 1 or 2 for powexec_slot, powexec_altslot and powexec_alt2slot; -1 otherwise. */
    public int trayKind(){return id.startsWith("slot:")?0:id.startsWith("altslot:")?1:id.startsWith("alt2slot:")?2:-1;}
    /** 1-10 for a tray slot action, else 0. */
    public int traySlot(){return trayKind()<0?0:Integer.parseInt(id.substring(id.indexOf(':')+1));}
    /** The display name a power-by-name action executes, else null. */
    public String powerName(){return id.startsWith("power:")?id.substring(6):null;}
    /** The display name an inspiration-by-name action uses, else null. */
    public String inspirationName(){return id.startsWith("insp:")?id.substring(5):null;}
    @Override public String toString(){return id;}
}
