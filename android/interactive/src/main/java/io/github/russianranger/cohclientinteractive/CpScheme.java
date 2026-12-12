package io.github.russianranger.cohclientinteractive;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.*;

/**
 * ConsolePort controller layer: the saved scheme (consoleport.json in the app's files folder).
 *
 * Thirteen buttons each carry four actions, one per modifier set: none held, LT held, RT held,
 * LT and RT held. Start is fixed to the options menu so the menu can always be reached; the
 * triggers are the modifiers; the left stick walks. The right stick has two modes (0.13.100):
 * mouse look (it turns the camera; the cursor is hidden and parked) and the free cursor (it
 * moves the cursor as in the ordinary profile); the action native:LookToggle switches, on R3
 * by default. Four rings carry eight actions each, slice 0 at the top, clockwise.
 * The defaults follow the approved mockup, with the game's tray slots in the LT/RT sets so the
 * scheme works for every hero without naming powers. No Android classes (desktop tests).
 * 14.0.1 (owner, 2026-12-07): the HUD can be moved (x, y: its shift from the bottom centre as a
 * part of the game view's width and height) and takes the colour of the hero's side (theme:
 * auto follows the game, hero is blue, villain is red).
 */
public final class CpScheme {
    public static final String FILE_NAME="consoleport.json";
    public static final int FORMAT=1,MAX_BYTES=64*1024;
    /** Modifier sets in saved order: none, LT, RT, LT+RT. */
    public static final List<String> SETS=Collections.unmodifiableList(Arrays.asList("","LT","RT","LTRT"));
    /** ControllerInput source names of the bindable buttons, in the editor's order. */
    public static final List<String> BUTTONS=Collections.unmodifiableList(Arrays.asList(
            "DpadUp","DpadLeft","DpadRight","DpadDown","A","B","X","Y","L1","R1","L3","R3","Select"));
    public static final int RING_SIZE=8;
    public static final float MIN_SCALE=.6f,MAX_SCALE=1.4f,MIN_OPACITY=.3f,MAX_OPACITY=1f;
    /** 14.0.1: the HUD's shift: x from the centre (left is negative), y upwards from the bottom (0 to -MAX_SHIFT_Y). */
    public static final float MAX_SHIFT_X=.5f,MAX_SHIFT_Y=.85f;
    public static final List<String> THEMES=Collections.unmodifiableList(Arrays.asList("auto","hero","villain"));
    /** Mouse look: the camera's top turning speed, in degrees a second (the client clamps to 30-720). */
    public static final int MIN_LOOK_SPEED=60,MAX_LOOK_SPEED=360,DEFAULT_LOOK_SPEED=180;
    static final String LOOK_TOGGLE="native:"+CpAction.LOOK_TOGGLE;

    /** button → four action ids (null = nothing). */
    public final Map<String,List<String>> buttons;
    /** ring id → eight action ids (null = empty slice). */
    public final Map<String,List<String>> rings;
    /** Draw the button HUD; big icons show the held set; small modifier icons; rings press-point-release; right stick wakes the pointer (A clicks, B closes). */
    public final boolean hud,swap,petals,hold,pointerWake;
    public final float scale,opacity;
    /** 0.13.100: the right stick starts in mouse look when a hero enters the world (off: as the free cursor). */
    public final boolean look;
    public final int lookSpeed;
    /** 14.0.1: where the HUD sits and which side's colours it wears. */
    public final float x,y;
    public final String theme;

    private CpScheme(Draft d){
        this.buttons=freeze(d.buttons);this.rings=freeze(d.rings);
        this.hud=d.hud;this.swap=d.swap;this.petals=d.petals;this.hold=d.hold;this.pointerWake=d.pointerWake;this.scale=d.scale;this.opacity=d.opacity;
        this.look=d.look;this.lookSpeed=d.lookSpeed;
        this.x=d.x;this.y=d.y;this.theme=d.theme;
        validate();
    }
    private static Map<String,List<String>> freeze(Map<String,List<String>> map){
        Map<String,List<String>> copy=new LinkedHashMap<>();
        for(Map.Entry<String,List<String>> e:map.entrySet())copy.put(e.getKey(),Collections.unmodifiableList(new ArrayList<>(e.getValue())));
        return Collections.unmodifiableMap(copy);
    }
    private void validate(){
        if(!buttons.keySet().equals(new HashSet<>(BUTTONS)))throw new IllegalArgumentException("The scheme must list every button: "+BUTTONS);
        for(Map.Entry<String,List<String>> e:buttons.entrySet()){
            if(e.getValue().size()!=SETS.size())throw new IllegalArgumentException(e.getKey()+" needs four actions (none, LT, RT, LT+RT)");
            for(String id:e.getValue())if(id!=null&&!CpAction.valid(id))throw new IllegalArgumentException("Unknown action "+id+" on "+e.getKey());
        }
        if(!rings.keySet().equals(new HashSet<>(CpAction.RINGS)))throw new IllegalArgumentException("The scheme must list the rings "+CpAction.RINGS);
        for(Map.Entry<String,List<String>> e:rings.entrySet()){
            if(e.getValue().size()!=RING_SIZE)throw new IllegalArgumentException("Ring "+e.getKey()+" needs eight slices");
            for(String id:e.getValue()){
                if(id==null)continue;
                CpAction action=CpAction.find(id);
                if(action==null)throw new IllegalArgumentException("Unknown action "+id+" in ring "+e.getKey());
                if(action.kind==CpAction.Kind.RING)throw new IllegalArgumentException("A ring cannot open another ring");
            }
        }
        if(!Float.isFinite(scale)||scale<MIN_SCALE||scale>MAX_SCALE)throw new IllegalArgumentException("HUD size must be between 0.6 and 1.4");
        if(!Float.isFinite(opacity)||opacity<MIN_OPACITY||opacity>MAX_OPACITY)throw new IllegalArgumentException("HUD opacity must be between 0.3 and 1");
        if(lookSpeed<MIN_LOOK_SPEED||lookSpeed>MAX_LOOK_SPEED)throw new IllegalArgumentException("Mouse look speed must be between "+MIN_LOOK_SPEED+" and "+MAX_LOOK_SPEED+" degrees a second");
        if(!Float.isFinite(x)||Math.abs(x)>MAX_SHIFT_X||!Float.isFinite(y)||y>0||y<-MAX_SHIFT_Y)throw new IllegalArgumentException("The HUD's place is outside the game view");
        if(theme==null||!THEMES.contains(theme))throw new IllegalArgumentException("The HUD colours must be one of "+THEMES);
    }
    /** The scheme has the mouse look switch on a button or in a ring. */
    public boolean hasLookToggle(){
        for(List<String> list:buttons.values())if(list.contains(LOOK_TOGGLE))return true;
        for(List<String> list:rings.values())if(list.contains(LOOK_TOGGLE))return true;
        return false;
    }

    /** The action id on a button in a modifier set (0 none, 1 LT, 2 RT, 3 LT+RT), or null. */
    public String action(String button,int set){List<String> list=buttons.get(button);return list==null||set<0||set>=SETS.size()?null:list.get(set);}
    public String slice(String ring,int index){List<String> list=rings.get(ring);return list==null||index<0||index>=RING_SIZE?null:list.get(index);}
    public static int setIndex(boolean lt,boolean rt){return lt&&rt?3:lt?1:rt?2:0;}
    public static String setLabel(int set){switch(set){case 1:return "LT";case 2:return "RT";case 3:return "LT + RT";default:return "No trigger";}}

    public static CpScheme defaults(){
        Draft d=new Draft();
        String[] face={"A","B","X","Y","DpadUp","DpadRight","DpadDown","DpadLeft"};
        String[] base={"jump","unselect","interact","follow","ring:travel","ring:pets","ring:windows","ring:insp"};
        for(int i=0;i<face.length;i++)d.set(face[i],base[i],"slot:"+(i+1),"altslot:"+(i+1),"alt2slot:"+(i+1));
        d.set("L1","target_enemy_prev","target_friend_prev","target_friend_near",null);
        d.set("R1","target_enemy_next","target_friend_next","assist",null);
        d.set("L3","autorun","native:ChatEntry",null,null);
        // 0.13.100: R3 switches the right stick between mouse look and the free cursor; the nearest enemy moved to LT + R3.
        d.set("R3",LOOK_TOGGLE,"target_enemy_near",null,null);
        d.set("Select","window:map",null,null,null);
        d.ring("travel","power:Sprint","power:Super Speed","power:Fly","power:Super Jump","power:Long Range Teleport","power:Ouroboros Portal","power:Mission Transporter","power:Base Transporter");
        List<String> insp=new ArrayList<>();for(String name:CpAction.SMALL_INSPIRATIONS)insp.add("insp:"+name);
        d.ring("insp",insp.toArray(new String[0]));
        d.ring("pets","pet:attack","pet:follow","pet:goto","pet:stay","pet:aggressive","pet:defensive","pet:passive","pet:dismiss");
        // The top slice is the keyboard (owner, 2026-12-03); the map window is on View.
        d.ring("windows","native:ChatEntry","window:powerlist","window:enhancements","window:salvage","window:recipes","window:contacts","window:badge","window:options");
        return d.build();
    }

    /** Mutable copy for the editor; build() validates. */
    public static final class Draft {
        public final Map<String,List<String>> buttons=new LinkedHashMap<>(),rings=new LinkedHashMap<>();
        public boolean hud=true,swap=true,petals=true,hold=true,pointerWake=true;
        public float scale=1f,opacity=.9f;
        public boolean look=true;
        public int lookSpeed=DEFAULT_LOOK_SPEED;
        public float x=0f,y=0f;
        public String theme="auto";
        public Draft(){
            for(String b:BUTTONS)buttons.put(b,new ArrayList<>(Arrays.asList(null,null,null,null)));
            for(String r:CpAction.RINGS)rings.put(r,new ArrayList<>(Collections.nCopies(RING_SIZE,(String)null)));
        }
        /**
         * 14.0.6 (owner, 2026-12-12: "some radial menus ... incorporate several travel powers at once when
         * in reality a hero will likely only have one or two"): empties the slices of a ring that use a
         * power by name the hero does not have. names: the display names of the hero's powers. Returns
         * how many slices were emptied.
         */
        public int keepPowers(String ring,Collection<String> names){
            List<String> slices=rings.get(ring);
            if(slices==null)return 0;
            Set<String> have=new HashSet<>();
            for(String name:names)have.add(name.toLowerCase(Locale.ROOT));
            int emptied=0;
            for(int i=0;i<slices.size();i++){
                String id=slices.get(i);
                if(id!=null&&id.startsWith("power:")&&!have.contains(id.substring(6).toLowerCase(Locale.ROOT))){slices.set(i,null);emptied++;}
            }
            return emptied;
        }
        public Draft(CpScheme from){
            this();
            for(String b:BUTTONS)buttons.put(b,new ArrayList<>(from.buttons.get(b)));
            for(String r:CpAction.RINGS)rings.put(r,new ArrayList<>(from.rings.get(r)));
            hud=from.hud;swap=from.swap;petals=from.petals;hold=from.hold;pointerWake=from.pointerWake;scale=from.scale;opacity=from.opacity;
            look=from.look;lookSpeed=from.lookSpeed;
            x=from.x;y=from.y;theme=from.theme;
        }
        /** The HUD's shift, kept inside what a scheme takes (the editor drags freely). */
        public void place(float nextX,float nextY){
            if(!Float.isFinite(nextX)||!Float.isFinite(nextY))return;
            x=Math.max(-MAX_SHIFT_X,Math.min(MAX_SHIFT_X,nextX));y=Math.max(-MAX_SHIFT_Y,Math.min(0f,nextY));
        }
        /** Exchange what two buttons do in their sets (the editor's drag from one block to another). */
        public void swap(String buttonA,int setA,String buttonB,int setB){
            List<String> a=buttons.get(buttonA),b=buttons.get(buttonB);
            if(a==null||b==null||setA<0||setA>=SETS.size()||setB<0||setB>=SETS.size())return;
            String moved=a.get(setA);a.set(setA,b.get(setB));b.set(setB,moved);
        }
        void set(String button,String none,String lt,String rt,String both){buttons.put(button,new ArrayList<>(Arrays.asList(none,lt,rt,both)));}
        void ring(String ring,String... slices){rings.put(ring,new ArrayList<>(Arrays.asList(slices)));}
        public CpScheme build(){return new CpScheme(this);}
        /**
         * A scheme saved before 0.13.100 has no mouse look switch. It goes on R3 when R3 still has
         * that version's default (the nearest enemy moves to LT + R3 when that is free), else on
         * R3's first free set. A scheme with all four R3 sets in use is left as it is.
         */
        void addLookToggle(){
            for(List<String> list:buttons.values())if(list.contains(LOOK_TOGGLE))return;
            for(List<String> list:rings.values())if(list.contains(LOOK_TOGGLE))return;
            List<String> r3=buttons.get("R3");
            if(r3==null||r3.size()!=SETS.size())return;
            if("target_enemy_near".equals(r3.get(0))){
                r3.set(0,LOOK_TOGGLE);
                if(r3.get(1)==null)r3.set(1,"target_enemy_near");
                return;
            }
            for(int set=0;set<r3.size();set++)if(r3.get(set)==null){r3.set(set,LOOK_TOGGLE);return;}
        }
    }

    // ---- consoleport.json ------------------------------------------------------------------
    public String toJson(){
        StringBuilder out=new StringBuilder("{\n  \"format\": "+FORMAT+",\n  \"settings\": {");
        out.append("\"hud\": ").append(hud).append(", \"swap\": ").append(swap).append(", \"petals\": ").append(petals)
           .append(", \"hold\": ").append(hold).append(", \"pointerWake\": ").append(pointerWake)
           .append(", \"scale\": ").append(scale).append(", \"opacity\": ").append(opacity)
           .append(", \"look\": ").append(look).append(", \"lookSpeed\": ").append(lookSpeed)
           .append(", \"x\": ").append(x).append(", \"y\": ").append(y).append(", \"theme\": ").append(Json.quote(theme)).append("},\n  \"buttons\": {\n");
        list(out,buttons);out.append("  },\n  \"rings\": {\n");list(out,rings);out.append("  }\n}\n");
        return out.toString();
    }
    private static void list(StringBuilder out,Map<String,List<String>> map){
        int n=0;
        for(Map.Entry<String,List<String>> e:map.entrySet()){
            out.append("    ").append(Json.quote(e.getKey())).append(": [");
            for(int i=0;i<e.getValue().size();i++){if(i>0)out.append(", ");String v=e.getValue().get(i);out.append(v==null?"null":Json.quote(v));}
            out.append(++n<map.size()?"],\n":"]\n");
        }
    }
    public static CpScheme parse(String text){
        Object root=new Json(text).document();
        Map<String,Object> top=Json.object(root,"scheme");
        if(!top.keySet().equals(new HashSet<>(Arrays.asList("format","settings","buttons","rings"))))throw new IllegalArgumentException("consoleport.json needs format, settings, buttons and rings");
        if(!(top.get("format") instanceof Double)||((Double)top.get("format"))!=FORMAT)throw new IllegalArgumentException("Unsupported consoleport.json format");
        Draft d=new Draft();
        Map<String,Object> settings=Json.object(top.get("settings"),"settings");
        // The two mouse look settings came with 0.13.100: a file saved before has neither and gets the defaults.
        Set<String> earlier=new HashSet<>(Arrays.asList("hud","swap","petals","hold","pointerWake","scale","opacity")),now=new HashSet<>(earlier);
        now.addAll(Arrays.asList("look","lookSpeed"));
        // 14.0.1 added the HUD's place and colours: a 0.13.100 file has neither and keeps the defaults.
        Set<String> placed=new HashSet<>(now);placed.addAll(Arrays.asList("x","y","theme"));
        boolean before=settings.keySet().equals(earlier),unplaced=before||settings.keySet().equals(now);
        if(!unplaced&&!settings.keySet().equals(placed))throw new IllegalArgumentException("Unexpected settings in consoleport.json");
        d.hud=Json.bool(settings.get("hud"));d.swap=Json.bool(settings.get("swap"));d.petals=Json.bool(settings.get("petals"));
        d.hold=Json.bool(settings.get("hold"));d.pointerWake=Json.bool(settings.get("pointerWake"));
        d.scale=Json.number(settings.get("scale"));d.opacity=Json.number(settings.get("opacity"));
        if(!before){
            d.look=Json.bool(settings.get("look"));
            float speed=Json.number(settings.get("lookSpeed"));
            if(speed!=Math.rint(speed))throw new IllegalArgumentException("Mouse look speed must be a whole number");
            d.lookSpeed=(int)speed;
        }
        if(!unplaced){
            d.x=Json.number(settings.get("x"));d.y=Json.number(settings.get("y"));
            if(!(settings.get("theme") instanceof String))throw new IllegalArgumentException("Expected a theme name");
            d.theme=(String)settings.get("theme");
        }
        d.buttons.clear();d.rings.clear();
        for(Map.Entry<String,Object> e:Json.object(top.get("buttons"),"buttons").entrySet())d.buttons.put(e.getKey(),Json.ids(e.getValue()));
        for(Map.Entry<String,Object> e:Json.object(top.get("rings"),"rings").entrySet())d.rings.put(e.getKey(),Json.ids(e.getValue()));
        if(before)d.addLookToggle();
        return d.build();
    }
    /** null when the file is absent; throws when it is present and refused. */
    public static CpScheme load(File file)throws IOException{
        if(!file.exists())return null;
        if(!file.isFile()||file.length()>MAX_BYTES)throw new IOException("consoleport.json is not a small regular file");
        byte[] data=new byte[(int)file.length()];
        try(DataInputStream in=new DataInputStream(new FileInputStream(file))){in.readFully(data);}
        return parse(new String(data,StandardCharsets.UTF_8));
    }
    /** Atomic: a temporary file beside it, then rename. */
    public void save(File file)throws IOException{writeAtomic(file,toJson().getBytes(StandardCharsets.UTF_8));}
    static void writeAtomic(File file,byte[] data)throws IOException{
        File parent=file.getAbsoluteFile().getParentFile();
        if(parent==null||!parent.isDirectory())throw new IOException("Missing folder for "+file.getName());
        File tmp=new File(parent,file.getName()+".tmp");
        try(FileOutputStream out=new FileOutputStream(tmp)){out.write(data);out.getFD().sync();}
        if(!tmp.renameTo(file)){tmp.delete();throw new IOException("Could not replace "+file.getName());}
    }

    /** Strict JSON reader for this file only: objects, arrays, strings, numbers, booleans, null. */
    static final class Json {
        private final String s;private int i;
        Json(String s){this.s=s;}
        Object document(){Object v=value(0);space();if(i!=s.length())throw error("trailing text");return v;}
        private IllegalArgumentException error(String why){return new IllegalArgumentException("consoleport.json: "+why+" at "+i);}
        private void space(){while(i<s.length()&&" \t\r\n".indexOf(s.charAt(i))>=0)i++;}
        private Object value(int depth){
            if(depth>8)throw error("too deep");
            space();if(i>=s.length())throw error("unexpected end");
            char c=s.charAt(i);
            if(c=='{'){i++;Map<String,Object> m=new LinkedHashMap<>();space();if(peek('}'))return m;
                while(true){space();String k=string();space();expect(':');if(m.put(k,value(depth+1))!=null)throw error("duplicate key "+k);space();if(peek('}'))return m;expect(',');}}
            if(c=='['){i++;List<Object> l=new ArrayList<>();space();if(peek(']'))return l;
                while(true){l.add(value(depth+1));space();if(peek(']'))return l;expect(',');}}
            if(c=='"')return string();
            if(s.startsWith("true",i)){i+=4;return Boolean.TRUE;}
            if(s.startsWith("false",i)){i+=5;return Boolean.FALSE;}
            if(s.startsWith("null",i)){i+=4;return null;}
            int start=i;while(i<s.length()&&"+-0123456789.eE".indexOf(s.charAt(i))>=0)i++;
            if(start==i)throw error("unexpected character");
            try{return Double.valueOf(s.substring(start,i));}catch(NumberFormatException e){throw error("bad number");}
        }
        private boolean peek(char c){if(i<s.length()&&s.charAt(i)==c){i++;return true;}return false;}
        private void expect(char c){if(!peek(c))throw error("expected "+c);}
        private String string(){
            expect('"');StringBuilder b=new StringBuilder();
            while(true){
                if(i>=s.length())throw error("unterminated string");
                char c=s.charAt(i++);
                if(c=='"')return b.toString();
                if(c<0x20)throw error("control character in string");
                if(c!='\\'){b.append(c);continue;}
                if(i>=s.length())throw error("bad escape");
                char e=s.charAt(i++);
                switch(e){case '"':case '\\':case '/':b.append(e);break;case 'b':b.append('\b');break;case 'f':b.append('\f');break;
                    case 'n':b.append('\n');break;case 'r':b.append('\r');break;case 't':b.append('\t');break;
                    case 'u':if(i+4>s.length())throw error("bad escape");try{b.append((char)Integer.parseInt(s.substring(i,i+4),16));}catch(NumberFormatException x){throw error("bad escape");}i+=4;break;
                    default:throw error("bad escape");}
            }
        }
        static String quote(String v){
            StringBuilder b=new StringBuilder("\"");
            for(char c:v.toCharArray()){if(c=='"'||c=='\\')b.append('\\').append(c);else if(c<0x20)b.append(String.format("\\u%04x",(int)c));else b.append(c);}
            return b.append('"').toString();
        }
        @SuppressWarnings("unchecked") static Map<String,Object> object(Object v,String what){if(!(v instanceof Map))throw new IllegalArgumentException(what+" must be an object");return (Map<String,Object>)v;}
        static boolean bool(Object v){if(!(v instanceof Boolean))throw new IllegalArgumentException("Expected true or false");return (Boolean)v;}
        static float number(Object v){if(!(v instanceof Double))throw new IllegalArgumentException("Expected a number");return ((Double)v).floatValue();}
        static List<String> ids(Object v){
            if(!(v instanceof List))throw new IllegalArgumentException("Expected a list of action ids");
            List<String> out=new ArrayList<>();
            for(Object item:(List<?>)v){if(item!=null&&!(item instanceof String))throw new IllegalArgumentException("Action ids are strings or null");out.add((String)item);}
            return out;
        }
    }
}
