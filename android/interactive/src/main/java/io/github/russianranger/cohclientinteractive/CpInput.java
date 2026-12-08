package io.github.russianranger.cohclientinteractive;

import java.util.*;

/**
 * ConsolePort controller layer: the buttons while the mode is on.
 *
 * ControllerManager hands this class the face buttons, shoulders, triggers, stick presses,
 * Start, Select and the D-pad; the sticks stay with ControllerInput (left stick W A S D, right
 * stick cursor), whose base layer has nothing else while the mode is on. In mouse look the
 * right stick comes here instead (look).
 *
 *  - LT and RT are modifiers: the set is none, LT, RT or LT+RT (CpScheme.setIndex).
 *  - A COMMAND presses its spare key chord (CpBindFile) on button down. Only one chord is down
 *    at a time: a new chord first releases the old one, so two modifiers are never held together
 *    (the game would run both modifier binds). A chord stays down at least TAP_MS and, for "+"
 *    commands such as jump, while the button is held.
 *  - A RING opens a radial menu. Hold mode: press, point with the right stick, release to use.
 *    A quick tap (under RING_TAP_MS) leaves it open: A uses, B or the opener closes, the D-pad
 *    points. Tap mode (setting "hold" off) always behaves like the tap.
 *  - NATIVE outputs go to the existing ControllerBridge: mouse buttons, Escape and Tab are held
 *    with the button; the menu, Enter, the text dialog and the wheel fire once.
 *  - Pointer wake (ConsolePort's interface cursor): for POINTER_AWAKE_MS after the right stick
 *    moves the cursor, or while the game reports a dialog (CpHudState), A is a left click and
 *    B is Escape when no trigger is held.
 *  - Start always opens the options menu.
 *  - The right stick has two modes (0.13.100; owner: "a way to alternate the cursor from a
 *    mouselook mode and a free cursor mode ... the cursor needs to pin itself in the middle and
 *    hide itself"). Free cursor: the stick moves the cursor, as above. Mouse look: the stick
 *    turns the camera. The app's pointer is absolute, so the game takes the turning from where
 *    the pointer is held (client patch 0143): this class parks the pointer at the middle of the
 *    game, hidden, and offsets it by the stick (Look.aim); the game turns at a rate read from
 *    that offset. The action native:LookToggle switches the mode (R3 by default). The game's
 *    look follows through two chords of the bind file (CpBindFile.LOOK_ON, LOOK_OFF), pressed
 *    here whenever the look wanted differs from the look the game reports (or, without a
 *    report, a few times). The look is wanted while the mode is mouse look, a hero is in the
 *    world with the binds loaded, and no dialog of the game is up; a touch on the game also
 *    ends it. The pointer stays parked until the game reports the look off (LOOK_SETTLE_MS
 *    without a report), so leaving never turns the camera; the cursor then shows at the middle,
 *    where it was held. While parked the pointer's beat (two bits, CpLook) steps about every
 *    LOOK_BEAT_MS: the game ends a look it hears nothing from.
 *  - Menus (setMenus): while the game shows a full-screen menu (login, character list, creator,
 *    level-up) nothing there takes a bind, so the buttons are pointer buttons: A is a left
 *    click, B is Escape, X is Enter, Y and L3 open the text dialog, the D-pad is the arrow keys.
 *    The triggers and rings do nothing until a hero is in the world again.
 *
 * Outputs go to a ControllerInput.Sink (the activity's ControllerBridge), so every key keeps the
 * bridge's gates. No Android classes: desktop tests run this with a recording sink.
 */
public final class CpInput {
    public interface Listener {void changed();}
    public interface Clock {long now();}
    /** What mouse look needs of the game view (ClientSurface, through the activity). */
    public interface Look {
        /** Parked: the cursor is hidden and held at the middle of the game. Free: it shows again, at the middle. */
        void parked(boolean parked);
        /** While parked: the right stick's turn, -1 to 1 on each axis, and the beat (0 to 3, CpLook). */
        void aim(float x,float y,int beat);
    }
    static final Set<String> SOURCES=Collections.unmodifiableSet(new HashSet<>(Arrays.asList(
            "A","B","X","Y","L1","R1","L2","R2","L3","R3","Start","Select","DpadUp","DpadDown","DpadLeft","DpadRight")));
    /** Same analog-as-button hysteresis as ControllerInput (triggers and hat). */
    static final float PRESS=ControllerInput.PRESS,RELEASE=ControllerInput.RELEASE;
    static final long FLASH_MS=160,TAP_MS=80,RING_TAP_MS=350,POINTER_AWAKE_MS=4000,HINT_MS=1600,CHAT_ENTER_MS=700;
    static final float RING_POINT=.5f;
    /** Mouse look: waits before the look chord is pressed again, tries, the pointer's stay after "off", the beat's period (it varies by LOOK_BEAT_VARY_MS so no steady frame time of the game falls in step with it), the stick's curve. */
    static final long LOOK_RETRY_MS=800,LOOK_SLOW_RETRY_MS=5000,LOOK_BLIND_RETRY_MS=1500,LOOK_SETTLE_MS=350,LOOK_BEAT_MS=120,LOOK_BEAT_VARY_MS=32;
    static final int LOOK_FAST_TRIES=6,LOOK_BLIND_TRIES=3;
    static final double LOOK_CURVE=1.5;
    private static final Map<String,Integer> DPAD_SLICE=new HashMap<>();
    static {DPAD_SLICE.put("DpadUp",0);DPAD_SLICE.put("DpadRight",2);DPAD_SLICE.put("DpadDown",4);DPAD_SLICE.put("DpadLeft",6);}

    /** An open ring: the scheme ring id, the button that opened it, the slice pointed at (-1 none). */
    public static final class Ring {
        public final String id,opener;final long opened;
        public int selected=-1;public boolean sticky;
        Ring(String id,String opener,long opened,boolean sticky){this.id=id;this.opener=opener;this.opened=opened;this.sticky=sticky;}
    }
    private static final class Tap {final String action;final long at;Tap(String action,long at){this.action=action;this.at=at;}}

    private final ControllerInput.Sink sink;
    private final Listener listener;
    private final Clock clock;
    private CpScheme scheme=CpScheme.defaults();
    private CpBindFile.Result binds=CpBindFile.generate(scheme);
    private boolean active,dialogOpen,awakeShown,menus;
    // 14.0.3: the game has loaded this scheme's bind file (true also for a game that does not say); its chat line is open.
    private boolean bindsReady=true,chatOpen;
    private long chatEnterAt;
    private final Set<String> held=new HashSet<>();
    private Ring ring;
    // The one chord down: its atoms, the button keeping it down (null once released) and its earliest release.
    private String[] chord;private String chordButton;private long chordUntil;
    private final Map<String,String> heldNatives=new HashMap<>();
    private final List<Tap> nativeTaps=new ArrayList<>();
    private final Map<String,Long> flash=new HashMap<>();
    private long pointerUntil,hintUntil;private String hint="";
    // Mouse look: the player's mode; whether the game can take the chords; the game's own word;
    // what the last chord asked; the pointer's state; the stick.
    private Look look;
    private boolean lookMode=scheme.look,lookReady,lookKnown,lookReported,lookSent,lookParked;
    private long lookSentAt,lookOffAt,lookBeatAt;
    private int lookTries,lookBeat,lookBeats;
    private float stickX,stickY,aimedX,aimedY;

    public CpInput(ControllerInput.Sink sink,Listener listener,Clock clock){this.sink=sink;this.listener=listener;this.clock=clock;}

    /**
     * ControllerInput's only layer while the mode is on: the sticks as the profile's Main layer
     * binds them (W A S D and the cursor by default), every button None (this class has them).
     * A stick bound to a layer switch gets None: there is one layer.
     */
    static List<ControllerInput.Layer> baseLayers(Map<String,String> main){
        Map<String,String> map=new LinkedHashMap<>();
        for(String source:ControllerInput.SOURCES){
            String action=main==null?null:main.get(source);
            boolean stick=source.startsWith("Left")||source.startsWith("Right");
            map.put(source,stick&&action!=null&&!ControllerInput.isLayerAction(action)&&!action.equals("Inherit")?action:"None");
        }
        return Collections.singletonList(new ControllerInput.Layer("ConsolePort",map));
    }

    /** A new scheme: everything held is released first. */
    public void configure(CpScheme next){releaseAll();scheme=next;binds=CpBindFile.generate(next);lookMode=next.look;changed();}
    public void setLook(Look target){look=target;}
    public CpScheme scheme(){return scheme;}
    public CpBindFile.Result binds(){return binds;}
    public void activate(boolean enabled){if(!enabled)releaseAll();active=enabled;}
    public boolean active(){return active;}

    // ---- input -------------------------------------------------------------------------------
    public static boolean handles(String source){return SOURCES.contains(source);}
    public void value(String source,float magnitude){
        if(!SOURCES.contains(source))return;
        if(!Float.isFinite(magnitude))magnitude=0;
        if(!active)return;
        boolean before=held.contains(source),down=magnitude>=(before?RELEASE:PRESS);
        if(down==before)return;
        if(down){held.add(source);onDown(source);}else{held.remove(source);onUp(source);}
        changed();
    }
    /** Right stick while a ring is open: returns true when the stick belongs to the ring (no cursor motion). */
    public boolean point(float x,float y){
        if(!active||menus||ring==null)return false;
        if(!Float.isFinite(x)||!Float.isFinite(y))return true;
        if(Math.hypot(x,y)>RING_POINT){
            double degrees=Math.toDegrees(Math.atan2(y,x));
            int slice=(int)Math.round(((degrees+90+360)%360)/45)%CpScheme.RING_SIZE;
            if(slice!=ring.selected){ring.selected=slice;changed();}
        }
        return true;
    }
    /**
     * Right stick in mouse look: returns true while the pointer is parked (the cursor must not
     * move). The deflection past the deadzone, rescaled and curved, is what tick() aims with.
     */
    public boolean look(float x,float y,float deadzone){
        if(!Float.isFinite(x)||!Float.isFinite(y)){x=0;y=0;}
        double size=Math.hypot(x,y),dead=Math.max(0,Math.min(.95,deadzone));
        if(size<=dead){stickX=0;stickY=0;}
        else{
            double turn=Math.pow((Math.min(1,size)-dead)/(1-dead),LOOK_CURVE);
            stickX=(float)(x/size*turn);stickY=(float)(y/size*turn);
        }
        return active&&lookParked;
    }
    /** The hero is in the world and this hero's binds are loaded: the look chords will be taken. */
    public void setLookReady(boolean ready){lookReady=ready;}
    /** The game's own word on the stick look (HUD state, client patch 0143); known is false without it. */
    public void setLookReport(boolean known,boolean on){lookKnown=known;lookReported=known&&on;}
    /** A finger on the game while the pointer is parked: the player wants the cursor. */
    public void touched(){
        if(!lookMode||!lookParked)return;
        lookMode=false;showHint("Free cursor",clock.now());changed();
    }
    /** Another session, or the layer was switched off: nothing is known and the pointer is free. */
    public void lookReset(){
        lookMode=scheme.look;lookReady=false;lookKnown=false;lookReported=false;lookSent=false;lookTries=0;lookOffAt=0;
        stickX=0;stickY=0;
        if(lookParked){lookParked=false;if(look!=null)look.parked(false);changed();}
    }
    public boolean lookMode(){return lookMode;}
    public boolean lookParked(){return lookParked;}
    private boolean lookWanted(){return active&&lookMode&&lookReady&&!menus&&!dialogOpen&&!chatOpen;}
    /**
     * 14.0.3 (owner, 2026-12-08: after Save in the arranger "the controls mess up ... its like thw
     * controls shift"): a scheme's chords are made anew from its layout, so they mean something
     * only to a game that has loaded the same bind file. Until the game says it has (client patch
     * 0146), a command sends nothing and says why.
     */
    public void setBindsReady(boolean ready){bindsReady=ready;}
    public boolean bindsReady(){return bindsReady;}
    /**
     * 14.0.3 (same report: "the chat box continuously gets typed into"): while the game's chat line
     * has the keyboard no bind runs and a chord with a letter is typed into it. Commands then send
     * nothing and say so, the look is not asked for, and B closes the line (Escape empties it; Enter
     * on the empty line leaves it, sent only if the game still reports the line open).
     */
    public void setChatOpen(boolean open){if(open!=chatOpen){chatOpen=open;if(!open)chatEnterAt=0;changed();}}
    public boolean chatOpen(){return chatOpen;}
    /** True when the command may go out; else the hint says why not. */
    private boolean commandsOpen(long now){
        if(chatOpen){showHint("The chat line is open: B closes it",now);return false;}
        if(!bindsReady){showHint("The game is loading this layout",now);return false;}
        return true;
    }
    private void park(boolean parked){
        lookParked=parked;lookBeatAt=0;aimedX=0;aimedY=0;
        if(look!=null)look.parked(parked);
        changed();
    }
    private void lookChord(boolean on,long now){
        pressChord(on?CpBindFile.LOOK_ON:CpBindFile.LOOK_OFF,null,now);
        lookSent=on;lookSentAt=now;
        if(!on)lookOffAt=now;
    }
    private void lookTick(long now){
        boolean want=lookWanted();
        // 14.0.1 (client patch 0144): the game starts the look itself when a hero enters the world. A look it
        // reports that this class never asked for counts as asked for: wanted, it is kept without a chord;
        // unwanted (a dialog is up, the mode is the free cursor), the off chord below ends it.
        if(lookKnown&&lookReported&&!lookSent&&lookTries==0){lookSent=true;lookSentAt=now;lookTries=1;}
        // The pointer parks before the look-on chord goes out: the place the game keeps for its cursor is the middle.
        if(want&&!lookParked)park(true);
        if(lookKnown&&lookReported==lookSent&&lookTries>1)lookTries=1;
        if(want!=lookSent){
            if(chord==null){lookChord(want,now);lookTries=1;}
        }else if(lookTries>0&&chord==null&&(lookKnown?lookReported!=lookSent:lookTries<LOOK_BLIND_TRIES)){
            // Not taken yet (the game was busy, the chord met a closed gate), or the game ended the look by itself.
            long wait=lookKnown?(lookTries<LOOK_FAST_TRIES?LOOK_RETRY_MS:LOOK_SLOW_RETRY_MS):LOOK_BLIND_RETRY_MS;
            if(now-lookSentAt>=wait){lookChord(want,now);lookTries++;}
        }
        boolean parked=want||lookSent||lookKnown&&lookReported||lookOffAt!=0&&now-lookOffAt<LOOK_SETTLE_MS;
        if(parked!=lookParked)park(parked);
        if(!parked||look==null)return;
        // The stick turns only while the look is wanted; an open ring has the stick.
        float x=want&&ring==null?stickX:0,y=want&&ring==null?stickY:0;
        // The beat: every LOOK_BEAT_MS, every third time LOOK_BEAT_VARY_MS later.
        // 14.0.1: only for a look that is wanted or was asked for. A look the game still reports after the off
        // chord (the chord met a closed gate, or the binds are not this scheme's) hears nothing and ends by itself.
        boolean beat=(want||lookSent)&&now-lookBeatAt>=LOOK_BEAT_MS+(lookBeats%3==2?LOOK_BEAT_VARY_MS:0);
        if(beat){lookBeat=(lookBeat+1)%CpLook.BEATS;lookBeats++;lookBeatAt=now;}
        if(beat||x!=aimedX||y!=aimedY){aimedX=x;aimedY=y;look.aim(x,y,lookBeat);}
    }
    /** The right stick moved the cursor (ControllerManager, beyond the deadzone). */
    public void pointerActivity(){
        if(!active||!scheme.pointerWake)return;
        pointerUntil=clock.now()+POINTER_AWAKE_MS;
        if(!awakeShown){awakeShown=true;changed();}
    }
    /** From the game's HUD state: a dialog, contact, store or trade window wants the cursor. */
    public void setDialogOpen(boolean open){if(open!=dialogOpen){dialogOpen=open;changed();}}
    /** The game shows a full-screen menu and no hero is in the world: the buttons become pointer buttons. */
    public void setMenus(boolean on){
        if(on==menus)return;
        // Buttons still held keep their output until they are released (onUp), but a chord, a ring and a hint end here.
        releaseChord();ring=null;hint="";hintUntil=0;
        menus=on;changed();
    }
    public boolean menus(){return menus;}
    /** Every 16 ms from ControllerManager: timed releases and expiring hints. */
    public void tick(){
        long now=clock.now();
        if(chord!=null&&chordButton==null&&now>=chordUntil)releaseChord();
        for(Iterator<Tap> it=nativeTaps.iterator();it.hasNext();){Tap tap=it.next();if(now>=tap.at){it.remove();sink.button(tap.action,false);}}
        // B on an open chat line: Escape emptied it; if the game still reports it open after CHAT_ENTER_MS, Enter leaves it.
        if(chatEnterAt!=0&&now>=chatEnterAt){chatEnterAt=0;if(chatOpen){releaseChord();sink.button("Enter",true);nativeTaps.add(new Tap("Enter",now+TAP_MS));}}
        boolean awake=pointerAwake(now);
        if(awake!=awakeShown){awakeShown=awake;changed();}
        if(hintUntil!=0&&now>=hintUntil){hintUntil=0;hint="";changed();}
        lookTick(now);
    }
    public void releaseAll(){
        releaseChord();
        for(String action:new ArrayList<>(heldNatives.values()))sink.button(action,false);
        heldNatives.clear();
        for(Tap tap:nativeTaps)sink.button(tap.action,false);
        nativeTaps.clear();held.clear();ring=null;hint="";hintUntil=0;chatEnterAt=0;
        // A parked pointer goes back to the middle: nothing turns while this class is not listening.
        stickX=0;stickY=0;
        if(lookParked&&look!=null&&(aimedX!=0||aimedY!=0)){aimedX=0;aimedY=0;look.aim(0,0,lookBeat);}
    }

    private void onDown(String b){
        long now=clock.now();flash.put(b,now+FLASH_MS);
        if(b.equals("Start")){sink.button("ClientMenu",true);return;}
        if(b.equals("L2")||b.equals("R2"))return;
        if(menus){menuButton(b);return;}
        if(ring!=null){ringButton(b,now);return;}
        int set=set();
        if(chatOpen&&set==0&&b.equals("B")){
            releaseChord();
            sink.button("Escape",true);nativeTaps.add(new Tap("Escape",now+TAP_MS));chatEnterAt=now+CHAT_ENTER_MS;
            return;
        }
        if(set==0&&pointerAwake(now)&&(b.equals("A")||b.equals("B"))){holdNative(b,b.equals("A")?"MouseLeft":"Escape");return;}
        String id=scheme.action(b,set);
        CpAction action=CpAction.find(id);
        if(action==null){showHint("Nothing on "+(set==0?"":CpScheme.setLabel(set)+" + ")+buttonLabel(b)+" yet",now);return;}
        switch(action.kind){
            case RING:if(commandsOpen(now))ring=new Ring(action.target,b,now,!scheme.hold);return;
            case NATIVE:nativeAction(b,action.target,now);return;
            default:command(action,b,now);
        }
    }
    private void onUp(String b){
        long now=clock.now();
        if(ring!=null&&b.equals(ring.opener))ringRelease(now);
        String n=heldNatives.remove(b);
        if(n!=null)sink.button(n,false);
        if(b.equals(chordButton)){chordButton=null;if(now>=chordUntil)releaseChord();}
    }
    /** A full-screen menu of the game: pointer buttons only (see the class comment). */
    private void menuButton(String b){
        switch(b){
            case "A":holdNative(b,"MouseLeft");return;
            case "B":holdNative(b,"Escape");return;
            case "X":releaseChord();sink.button("SendEnter",true);return;
            case "Y":case "L3":releaseChord();sink.button("TextEntry",true);return;
            case "DpadUp":holdNative(b,"ArrowUp");return;
            case "DpadDown":holdNative(b,"ArrowDown");return;
            case "DpadLeft":holdNative(b,"ArrowLeft");return;
            case "DpadRight":holdNative(b,"ArrowRight");return;
            default:
        }
    }
    private void command(CpAction action,String button,long now){
        if(!commandsOpen(now))return;
        String keys=binds.chordFor(action.id);
        if(keys==null){showHint("No spare key left for "+action.label+" (see ConsolePort bindings)",now);return;}
        // "+" commands (jump) stay down with the button; any other command only needs the press,
        // so its chord (and its modifier) goes up after TAP_MS whatever the button does.
        pressChord(keys,action.hold?button:null,now);
    }
    private void pressChord(String keys,String button,long now){
        releaseChord();
        chord=keys.split("\\+");chordButton=button;chordUntil=now+TAP_MS;
        for(String atom:chord)sink.button(atom,true);              // modifier first
    }
    private void releaseChord(){
        if(chord==null)return;
        String[] atoms=chord;chord=null;chordButton=null;
        for(int i=atoms.length-1;i>=0;i--)sink.button(atoms[i],false);   // key first, modifier last
    }
    private void nativeAction(String button,String action,long now){
        // No output meets a held chord's modifier: a key would become another chord, a click a
        // Ctrl-click (in the tray that makes a power the automatic one), text would be shifted.
        releaseChord();
        switch(action){
            case "ClientMenu":case "SendEnter":case "TextEntry":case "ChatEntry":sink.button(action,true);return;
            case CpAction.LOOK_TOGGLE:lookMode=!lookMode;showHint(lookMode?"Mouse look":"Free cursor",now);return;
            case "WheelUp":sink.wheel(1);return;
            case "WheelDown":sink.wheel(-1);return;
            default:
                if(button!=null)holdNative(button,action);
                else{sink.button(action,true);nativeTaps.add(new Tap(action,now+TAP_MS));}
        }
    }
    private void holdNative(String button,String action){
        releaseChord();
        String old=heldNatives.put(button,action);
        if(old!=null)sink.button(old,false);
        sink.button(action,true);
    }

    // ---- rings -------------------------------------------------------------------------------
    private void ringButton(String b,long now){
        if(b.equals("A")){if(ring.selected>=0)useSlice(ring.selected,now);else closeRing();return;}
        if(b.equals("B")||b.equals(ring.opener)&&ring.sticky){closeRing();return;}
        Integer slice=DPAD_SLICE.get(b);
        if(ring.sticky&&slice!=null)ring.selected=slice;
    }
    private void ringRelease(long now){
        if(ring.sticky)return;
        if(ring.selected>=0){useSlice(ring.selected,now);return;}
        if(now-ring.opened<RING_TAP_MS){ring.sticky=true;return;}
        closeRing();
    }
    private void closeRing(){ring=null;}
    private void useSlice(int index,long now){
        String id=scheme.slice(ring.id,index);ring=null;
        CpAction action=CpAction.find(id);
        if(action==null){showHint("That slice is empty",now);return;}
        if(action.kind==CpAction.Kind.NATIVE){nativeAction(null,action.target,now);return;}
        if(!commandsOpen(now))return;
        String keys=binds.chordFor(action.id);
        if(keys==null){showHint("No spare key left for "+action.label,now);return;}
        pressChord(keys,null,now);                                  // a tap: tick releases it after TAP_MS
    }

    // ---- state for the HUD -------------------------------------------------------------------
    public int set(){return menus?0:CpScheme.setIndex(held.contains("L2"),held.contains("R2"));}
    public boolean held(String source){return held.contains(source);}
    public Ring ring(){return ring;}
    public boolean flashing(String source){Long until=flash.get(source);return until!=null&&clock.now()<until;}
    public boolean pointerAwake(){return pointerAwake(clock.now());}
    private boolean pointerAwake(long now){return active&&!menus&&scheme.pointerWake&&(dialogOpen||now<pointerUntil&&!lookParked);}
    public String hint(){return hint;}
    private void showHint(String text,long now){hint=text;hintUntil=now+HINT_MS;}
    private void changed(){if(listener!=null)listener.changed();}
    static String buttonLabel(String source){
        switch(source){case "L1":return "LB";case "R1":return "RB";case "L2":return "LT";case "R2":return "RT";
            case "DpadUp":return "D-pad up";case "DpadDown":return "D-pad down";case "DpadLeft":return "D-pad left";case "DpadRight":return "D-pad right";
            default:return source;}
    }
}
