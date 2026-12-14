package io.github.russianranger.cohclientinteractive;

import java.nio.charset.StandardCharsets;
import java.util.*;

/**
 * The second-screen companion (14.0.9; owner, 2026-12-14: "a second screen companion ... maps,
 * controller settings, list of powers, enhancements, inspirations"): what the game reports
 * beside the controller's state file (client patch 0150), in consoleport-companion.txt:
 *
 *   COHCOMPANION 1
 *   seq 4
 *   game 1 12                        a hero is in the world; its database id
 *   zone City_01_01                  the map file's name
 *   bounds -3072 -2048 3072 4096 1   world min x, min z, max x, max z; sections
 *   pos 128 -340 707 -707            the hero's x and z, its facing (forward x and z, times 1000)
 *   mappic map_city_01_01            the zone map's picture is written (CpIconStore, MAP_SIDE at most)
 *   mark 4 -200 512 Atlas Station    a marker: type, x, z, name
 *   boost 25 0 Damage                an enhancement in the tray: level, combines, name
 *   spow Fire Blast                  a power with enhancements in its slots, then
 *   slot 25 0 Damage                 each of them
 *   salvage 3 Alchemical Silver
 *   recipe 1 Damage (Recipe)
 *   end
 *
 * Unknown lines are ignored; without the first and the last line the text is refused. No Android
 * classes (desktop tests).
 */
public final class CpCompanionState {
    public static final String FILE_NAME="consoleport-companion.txt";
    public static final int MAX_BYTES=32*1024,MAX_MARKS=128,MAX_ITEMS=256;
    public static final CpCompanionState EMPTY=new CpCompanionState();
    /** The marker types the map draws with a meaning of their own (the ICON_ values of the game's uiAutomap.h). */
    public static final int MARK_CONTACT=0,MARK_GATE=1,MARK_NEIGHBORHOOD=2,MARK_TRAIN=4,MARK_HOSPITAL=5,MARK_MISSION=6,
            MARK_THUMBTACK=7,MARK_STORE=9,MARK_WAYPOINT=15,MARK_TRAINER=29;

    public static final class Mark {
        public final int type,x,z;public final String name;
        Mark(int type,int x,int z,String name){this.type=type;this.x=x;this.z=z;this.name=name;}
    }
    /** A counted or levelled line: an enhancement (level, combines), salvage or a recipe (count, 0). */
    public static final class Item {
        public final int first,second;public final String name;
        /** For a slotted enhancement, the power it is in; else "". */
        public final String power;
        Item(int first,int second,String name,String power){this.first=first;this.second=second;this.name=name;this.power=power;}
    }

    public int seq,heroId;
    public boolean inGame,hasBounds,hasPosition;
    public String zone="",mapPicture;
    public int minX,minZ,maxX,maxZ,sections,x,z,forwardX,forwardZ;
    private final List<Mark> markList=new ArrayList<>();
    private final List<Item> boostList=new ArrayList<>(),slotList=new ArrayList<>(),salvageList=new ArrayList<>(),recipeList=new ArrayList<>();

    private CpCompanionState(){}

    public List<Mark> marks(){return Collections.unmodifiableList(markList);}
    public List<Item> boosts(){return Collections.unmodifiableList(boostList);}
    public List<Item> slotted(){return Collections.unmodifiableList(slotList);}
    public List<Item> salvage(){return Collections.unmodifiableList(salvageList);}
    public List<Item> recipes(){return Collections.unmodifiableList(recipeList);}

    /**
     * Where a world point is on the zone map's picture, as fractions of its width and height
     * (0 to 1 inside the zone), or null without bounds. The game draws x mirrored:
     * x' = width - (x - min x), y' = z - min z (uiAutomap.c).
     */
    public float[] onMap(int worldX,int worldZ){
        if(!hasBounds)return null;
        long width=(long)maxX-minX,height=(long)maxZ-minZ;
        if(width<=0||height<=0)return null;
        return new float[]{(float)(width-((long)worldX-minX))/width,(float)((long)worldZ-minZ)/height};
    }
    /** The hero's facing on the map picture in degrees, 0 up the picture and clockwise; 0 without a facing. */
    public float headingOnMap(){
        if(!hasPosition||forwardX==0&&forwardZ==0)return 0f;
        // On the picture x runs against world x and y runs with world z: the forward vector is (-fx, fz); up is -y.
        return (float)Math.toDegrees(Math.atan2(-forwardX,-forwardZ));
    }

    private static int number(String text)throws NumberFormatException{
        if(text.isEmpty()||text.length()>11)throw new NumberFormatException();
        return Integer.parseInt(text);
    }
    private static String clean(String name){
        String value=name.trim();
        return value.length()>64?value.substring(0,64):value;
    }
    /** null when the bytes are not one whole companion file. */
    public static CpCompanionState parse(byte[] data){
        if(data==null||data.length==0||data.length>MAX_BYTES)return null;
        String[] lines=new String(data,StandardCharsets.US_ASCII).split("\n",-1);
        int last=lines.length-1;
        while(last>=0&&lines[last].isEmpty())last--;
        if(last<1||!lines[0].equals("COHCOMPANION 1")||!lines[last].equals("end"))return null;
        CpCompanionState state=new CpCompanionState();
        String power="";
        for(int i=1;i<last;i++){
            String line=lines[i];
            int space=line.indexOf(' ');
            if(space<=0)continue;
            String word=line.substring(0,space),rest=line.substring(space+1);
            String[] f=rest.split(" ",-1);
            try{
                switch(word){
                    case "seq":state.seq=number(f[0]);break;
                    case "game":if(f.length>=2){state.inGame=f[0].equals("1");state.heroId=Math.max(0,number(f[1]));}break;
                    case "zone":state.zone=clean(rest);break;
                    case "bounds":if(f.length>=5){
                        int a=number(f[0]),b=number(f[1]),c=number(f[2]),d=number(f[3]);
                        if(c>a&&d>b){state.minX=a;state.minZ=b;state.maxX=c;state.maxZ=d;state.sections=number(f[4]);state.hasBounds=true;}
                    }break;
                    case "pos":if(f.length>=4){state.x=number(f[0]);state.z=number(f[1]);state.forwardX=number(f[2]);state.forwardZ=number(f[3]);state.hasPosition=true;}break;
                    case "mappic":if(CpIconStore.validKey(rest))state.mapPicture=rest;break;
                    case "mark":if(f.length>=3&&state.markList.size()<MAX_MARKS){
                        int head=f[0].length()+f[1].length()+f[2].length()+3;
                        state.markList.add(new Mark(number(f[0]),number(f[1]),number(f[2]),head<=rest.length()?clean(rest.substring(head)):""));
                    }break;
                    case "spow":power=clean(rest);break;
                    case "boost":case "slot":if(f.length>=3){
                        int head=f[0].length()+f[1].length()+2;
                        String name=clean(rest.substring(head));
                        List<Item> list=word.equals("boost")?state.boostList:state.slotList;
                        if(!name.isEmpty()&&list.size()<MAX_ITEMS)list.add(new Item(number(f[0]),number(f[1]),name,word.equals("slot")?power:""));
                    }break;
                    case "salvage":case "recipe":if(f.length>=2){
                        String name=clean(rest.substring(f[0].length()+1));
                        List<Item> list=word.equals("salvage")?state.salvageList:state.recipeList;
                        if(!name.isEmpty()&&list.size()<MAX_ITEMS)list.add(new Item(number(f[0]),0,name,""));
                    }break;
                    default:break;
                }
            }catch(NumberFormatException|IndexOutOfBoundsException ignored){}
        }
        return state;
    }
}
