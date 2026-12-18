package io.github.russianranger.cohclientinteractive;

import java.nio.charset.StandardCharsets;
import java.util.*;

/**
 * ConsolePort controller layer: what the game reports for the button HUD (client patch 0140).
 *
 * With ARMPORT_HUD_FILE set, the client rewrites a small text file (temporary file, then
 * rename) at most five times a second, only when something changed:
 *
 *   COHHUD 1
 *   seq 17
 *   game 1 12                  1 while a hero is in the world and no full-screen menu is up
 *                              (0: login, character list, creator, level-up); then the hero's
 *                              database id, 0 without a hero
 *   ui 0                       1 while a dialog, contact, store, trade or reward window is up
 *   look 0                     1 while the stick's mouse look is on (client patch 0143)
 *   binds 12                   the hero whose entry into the world loaded the bind file in the
 *                              game itself (client patch 0144; 0: none yet)
 *   side 0                     0 hero, 1 villain, 2 in Praetoria (client patch 0144)
 *   bindsfile 81c5a2f0         the bind file the game loaded last, as CpBindFile.hash of its bytes
 *                              (client patch 0146; 00000000: none yet). The game reads the file
 *                              again by itself when it changes
 *   chat 0                     1 while the game's chat line has the keyboard (client patch 0146)
 *   tray 0 1                   kind (0 powexec_slot, 1 altslot, 2 alt2slot) and the tray shown (1-10)
 *   slot 0 3 640 1 Fire Blast  kind, slot 1-10, ready 0-1000, flags, display name (rest of the line)
 *   icon 0 3 fireblast_blast   the slot's picture (client patch 0142): CpIconStore reads the file
 *   power fly_fly Fly          a click or toggle power the hero has, with its picture
 *   insp insp_heal_1 Respite   an inspiration the hero carries, with its picture
 *   end
 *
 * Flags: 1 toggle on, 2 auto power, 4 not enough endurance. Empty slots are not listed. A slot
 * holds a power, an inspiration or a macro. Picture lines appear once the picture's file is written.
 * Unknown lines are ignored (a newer client may add some); without "COHHUD 1" first and "end"
 * last the text is refused. No Android classes (desktop tests).
 */
public final class CpHudState {
    public static final String FILE_NAME="consoleport-hud.txt";
    public static final int MAX_BYTES=16*1024,FLAG_ACTIVE=1,FLAG_AUTO=2,FLAG_LOW_ENDURANCE=4;
    public static final CpHudState EMPTY=new CpHudState();

    public final int seq;
    public final boolean dialog;
    /** The file carried a game line (a client with patch 0140 always writes one). */
    public final boolean gameKnown;
    /** A hero is in the world and no full-screen menu is up; the hero's database id (0: none). */
    public final boolean inGame;
    public final int heroId;
    /** The file carried a look line (a client with patch 0143); the stick's mouse look is on. */
    public final boolean lookKnown,look;
    /** 14.0.1: the hero the game loaded the binds for by itself (0: none, or a client before patch 0144). */
    public final int bindsHero;
    /** 14.0.1: the file carried a side line; 0 hero, 1 villain, 2 in Praetoria. */
    public final boolean sideKnown;
    public final int side;
    /** 14.0.3: the file carried a bindsfile line (a client with patch 0146); the hash of the bind file it loaded last (0: none). */
    public final boolean bindsFileKnown;
    public final int bindsFile;
    /** 14.0.3: the game's chat line has the keyboard (binds do not run; keys are typed into it). */
    public final boolean chat;
    /** The hero's click and toggle powers the file lists, as {display name, picture key}, in the file's order. */
    private final List<String[]> powerList=new ArrayList<>();
    /** [kind][slot 1-10]: display name or null, ready 0-1000, flags, picture key or null. */
    private final String[][] names=new String[3][11],icons=new String[3][11];
    private final int[][] ready=new int[3][11],flags=new int[3][11];
    private final int[] trays=new int[3];
    /** Display name in lower case → picture key: the hero's powers and the inspirations carried. */
    private final Map<String,String> powerIcons=new HashMap<>(),inspIcons=new HashMap<>();
    /** 14.0.9: every inspiration the hero carries, as {display name, picture key}, one entry each, in the file's order. */
    private final List<String[]> inspList=new ArrayList<>();
    private CpHudState(){seq=-1;dialog=false;gameKnown=false;inGame=false;heroId=0;lookKnown=false;look=false;bindsHero=0;sideKnown=false;side=0;bindsFileKnown=false;bindsFile=0;chat=false;}
    private CpHudState(int seq,boolean dialog,boolean gameKnown,boolean inGame,int heroId,boolean lookKnown,boolean look,int bindsHero,boolean sideKnown,int side,
            boolean bindsFileKnown,int bindsFile,boolean chat){
        this.bindsFileKnown=bindsFileKnown;this.bindsFile=bindsFile;this.chat=chat;
        this.seq=seq;this.dialog=dialog;this.gameKnown=gameKnown;this.inGame=inGame;this.heroId=heroId;this.lookKnown=lookKnown;this.look=look;
        this.bindsHero=bindsHero;this.sideKnown=sideKnown;this.side=side;
    }

    /** null when the text is not a whole HUD file. */
    public static CpHudState parse(byte[] data){
        if(data==null||data.length==0||data.length>MAX_BYTES)return null;
        String[] lines=new String(data,StandardCharsets.UTF_8).split("\r?\n");
        if(lines.length<3||!lines[0].equals("COHHUD 1")||!lines[lines.length-1].equals("end"))return null;
        int seq=-1,heroId=0,bindsHero=0,side=0,bindsFile=0;boolean dialog=false,gameKnown=false,inGame=false,lookKnown=false,look=false,sideKnown=false,bindsFileKnown=false,chat=false;
        List<String[]> slots=new ArrayList<>(),icons=new ArrayList<>(),named=new ArrayList<>();int[] trays=new int[3];
        for(int i=1;i<lines.length-1;i++){
            String[] f=lines[i].split(" ",6);
            try{
                switch(f[0]){
                    case "seq":if(f.length==2)seq=Integer.parseInt(f[1]);break;
                    case "ui":if(f.length==2)dialog=f[1].equals("1");break;
                    case "game":if(f.length==3&&(f[1].equals("0")||f[1].equals("1"))){
                        int id=Integer.parseInt(f[2]);
                        if(id>=0){gameKnown=true;inGame=f[1].equals("1");heroId=id;}
                    }break;
                    case "tray":if(f.length==3){int k=Integer.parseInt(f[1]),t=Integer.parseInt(f[2]);if(k>=0&&k<3&&t>=1&&t<=10)trays[k]=t;}break;
                    case "slot":if(f.length==6)slots.add(f);break;
                    case "look":if(f.length==2&&(f[1].equals("0")||f[1].equals("1"))){lookKnown=true;look=f[1].equals("1");}break;
                    case "binds":if(f.length==2){int id=Integer.parseInt(f[1]);if(id>=0)bindsHero=id;}break;
                    case "side":if(f.length==2&&f[1].matches("[012]")){sideKnown=true;side=Integer.parseInt(f[1]);}break;
                    case "bindsfile":if(f.length==2&&f[1].matches("[0-9a-f]{8}")){bindsFileKnown=true;bindsFile=(int)Long.parseLong(f[1],16);}break;
                    case "chat":if(f.length==2)chat=f[1].equals("1");break;
                    case "icon":if(f.length==4)icons.add(f);break;
                    case "power":case "insp":{String[] n=lines[i].split(" ",3);if(n.length==3)named.add(n);}break;
                    // 14.0.4 (client patch 0149): the power set of the "power" lines that follow.
                    case "pset":{String[] n=lines[i].split(" ",2);if(n.length==2)named.add(new String[]{"pset","",n[1]});}break;
                    default:break;
                }
            }catch(NumberFormatException ignored){return null;}
        }
        if(seq<0)return null;
        CpHudState state=new CpHudState(seq,dialog&&(inGame||!gameKnown),gameKnown,inGame,heroId,lookKnown,look&&(inGame||!gameKnown),
                bindsHero,sideKnown&&inGame,side,bindsFileKnown,bindsFile,chat&&inGame);
        System.arraycopy(trays,0,state.trays,0,3);
        for(String[] f:slots){
            try{
                int kind=Integer.parseInt(f[1]),slot=Integer.parseInt(f[2]),r=Integer.parseInt(f[3]),fl=Integer.parseInt(f[4]);
                String name=f[5].trim();
                if(kind<0||kind>2||slot<1||slot>10||r<0||r>1000||fl<0||fl>7||name.isEmpty()||name.length()>64)continue;
                state.names[kind][slot]=name;state.ready[kind][slot]=r;state.flags[kind][slot]=fl;
            }catch(NumberFormatException ignored){}
        }
        for(String[] f:icons){
            try{
                int kind=Integer.parseInt(f[1]),slot=Integer.parseInt(f[2]);
                // A picture only for a slot that is listed.
                if(ok(kind,slot)&&state.names[kind][slot]!=null&&CpIconStore.validKey(f[3]))state.icons[kind][slot]=f[3];
            }catch(NumberFormatException ignored){}
        }
        String powerSet="";
        for(String[] n:named){
            String name=n[2].trim();
            if(n[0].equals("pset")){powerSet=name.length()>64?name.substring(0,64):name;continue;}
            if(!CpIconStore.validKey(n[1])||name.isEmpty()||name.length()>64)continue;
            if(n[0].equals("power")&&state.powerIcons.put(name.toLowerCase(Locale.ROOT),n[1])==null&&state.powerList.size()<256)state.powerList.add(new String[]{name,n[1],powerSet});
            else if(n[0].equals("insp")){state.inspIcons.put(name.toLowerCase(Locale.ROOT),n[1]);if(state.inspList.size()<40)state.inspList.add(new String[]{name,n[1]});}
        }
        return state;
    }
    public String name(int kind,int slot){return ok(kind,slot)?names[kind][slot]:null;}
    /** The picture key of a tray slot, or null. */
    public String icon(int kind,int slot){return ok(kind,slot)?icons[kind][slot]:null;}
    /**
     * The picture key for an action: a tray slot's own picture; a power or an inspiration by
     * name from the tray slot that holds it, else from the hero's list. null: the app's icon.
     */
    public String icon(CpAction action){
        if(action==null)return null;
        int[] where=locate(action);
        if(where!=null&&icons[where[0]][where[1]]!=null)return icons[where[0]][where[1]];
        if(action.powerName()!=null)return powerIcons.get(action.powerName().toLowerCase(Locale.ROOT));
        if(action.inspirationName()!=null)return inspIcons.get(action.inspirationName().toLowerCase(Locale.ROOT));
        return null;
    }
    /**
     * 14.0.1: the hero's click and toggle powers (the editor offers them), {display name, picture key, power set} each;
     * the set is "" from a game that does not name it (before client patch 0149).
     */
    public List<String[]> powers(){return Collections.unmodifiableList(powerList);}
    /** 14.0.9 (the second-screen companion): the inspirations carried, as {display name, picture key}; the same name once for each one carried. */
    public List<String[]> inspirations(){return Collections.unmodifiableList(inspList);}
    /**
     * 14.0.4 (owner, 2026-12-08: "There should be a way to change the powers to drag and drop based on power
     * set"): the names of the sets the listed powers belong to, in the game's order, each once.
     */
    public List<String> powerSets(){
        List<String> sets=new ArrayList<>();
        for(String[] power:powerList)if(!sets.contains(power[2]))sets.add(power[2]);
        return sets;
    }
    /** The powers of one set, in the game's order. */
    public List<String[]> powersOf(String set){
        List<String[]> out=new ArrayList<>();
        for(String[] power:powerList)if(power[2].equals(set))out.add(power);
        return out;
    }
    /**
     * The arranger's rows of powers: every row holds powers of one set only, perRow at most, a set after
     * the other in the game's order (a set with more powers takes several rows).
     */
    public List<List<String[]>> powerRows(int perRow){
        List<List<String[]>> rows=new ArrayList<>();
        int size=Math.max(1,perRow);
        for(String set:powerSets()){
            List<String[]> powers=powersOf(set);
            for(int from=0;from<powers.size();from+=size)rows.add(new ArrayList<>(powers.subList(from,Math.min(powers.size(),from+size))));
        }
        return rows;
    }
    /**
     * 14.0.5 (owner, 2026-12-09: "I would like powers to be displayed up to 3 rows"): the rows of
     * powerRows(perRow), rowsPerPage at a time. A row still holds one set only, so a page shows up to that
     * many sets, or one long set over several rows.
     */
    public List<List<List<String[]>>> powerPages(int perRow,int rowsPerPage){
        List<List<String[]>> rows=powerRows(perRow);
        List<List<List<String[]>>> pages=new ArrayList<>();
        int size=Math.max(1,rowsPerPage);
        for(int from=0;from<rows.size();from+=size)pages.add(new ArrayList<>(rows.subList(from,Math.min(rows.size(),from+size))));
        return pages;
    }
    /** The page of powerPages that holds the first row of a set, 0 for an unknown set. */
    public int powerPageOf(String set,int perRow,int rowsPerPage){return powerRowOf(set,perRow)/Math.max(1,rowsPerPage);}
    /** The first row of a set in powerRows(perRow), 0 for an unknown set. */
    public int powerRowOf(String set,int perRow){
        List<List<String[]>> rows=powerRows(perRow);
        for(int i=0;i<rows.size();i++)if(rows.get(i).get(0)[2].equals(set))return i;
        return 0;
    }
    /** Every picture key the file names. */
    public Set<String> iconKeys(){
        Set<String> keys=new LinkedHashSet<>();
        for(String[] row:icons)for(String key:row)if(key!=null)keys.add(key);
        keys.addAll(powerIcons.values());keys.addAll(inspIcons.values());
        return keys;
    }
    /** 0-1000; 1000 when ready or unknown. */
    public int ready(int kind,int slot){return ok(kind,slot)&&names[kind][slot]!=null?ready[kind][slot]:1000;}
    public int flags(int kind,int slot){return ok(kind,slot)?flags[kind][slot]:0;}
    public int tray(int kind){return kind>=0&&kind<3?trays[kind]:0;}
    private static boolean ok(int kind,int slot){return kind>=0&&kind<3&&slot>=1&&slot<=10;}
    /** {kind, slot} of the first slot holding this display name (case ignored), or null. */
    public int[] find(String name){
        if(name==null)return null;
        for(int k=0;k<3;k++)for(int s=1;s<=10;s++)if(name.equalsIgnoreCase(names[k][s]))return new int[]{k,s};
        return null;
    }
    /** Where an action's state lives: tray slot actions directly, powers by name through find(). */
    public int[] locate(CpAction action){
        if(action==null)return null;
        if(action.trayKind()>=0)return new int[]{action.trayKind(),action.traySlot()};
        return find(action.powerName());
    }
}
