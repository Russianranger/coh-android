package io.github.russianranger.cohclientinteractive;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Locale;

/**
 * The second screen's Powers page (14.0.21; owner, 2026-12-23: "for the second screen and powers,
 * would like to be able to manually add the powers I want, up to 20, all on the same screen
 * without having to scroll"). The page shows the powers the player chose for the hero, at most
 * MAX of them, as one grid that fills the screen; nothing scrolls. Until the player has chosen,
 * it shows the hero's first MAX powers. What is chosen is kept by the hero's ID, as the names the
 * game gives the powers. No Android classes (desktop tests).
 */
public final class CpCompanionPowers {
    public static final int MAX=20,MAX_NAME=64;
    private CpCompanionPowers(){}

    /** The stored text of a hero's choice: one name a line. Anything that is not a plain name is left out. */
    public static List<String> parse(String text){
        List<String> names=new ArrayList<>();
        if(text==null)return names;
        for(String line:text.split("\n")){
            String name=line.trim();
            if(names.size()<MAX&&plain(name)&&!has(names,name))names.add(name);
        }
        return names;
    }
    public static String text(List<String> names){
        StringBuilder out=new StringBuilder();
        for(String name:parse(String.join("\n",names)))out.append(name).append('\n');
        return out.toString();
    }
    static boolean plain(String name){
        if(name==null||name.isEmpty()||name.length()>MAX_NAME)return false;
        for(int i=0;i<name.length();i++)if(name.charAt(i)<32||name.charAt(i)>126)return false;
        return true;
    }
    public static boolean has(List<String> names,String name){
        for(String known:names)if(known.equalsIgnoreCase(name))return true;
        return false;
    }
    /** A tap in the chooser: a chosen power is taken off; another is added at the end unless MAX are chosen (then nothing changes). */
    public static List<String> toggle(List<String> names,String name){
        List<String> next=new ArrayList<>();
        boolean was=false;
        for(String known:names){if(known.equalsIgnoreCase(name))was=true;else next.add(known);}
        if(!was&&next.size()<MAX&&plain(name))next.add(name);
        return next;
    }
    /**
     * What the page shows: the chosen powers the hero has now, in the order they were chosen (a
     * power the hero no longer has is kept in the choice and simply not shown); with nothing
     * chosen, the hero's first MAX powers. Each entry is the game's own row (name, icon, set).
     */
    public static List<String[]> shown(List<String> chosen,List<String[]> powers){
        List<String[]> out=new ArrayList<>();
        if(powers==null)return out;
        if(chosen==null||chosen.isEmpty()){
            for(String[] power:powers)if(out.size()<MAX)out.add(power);
            return out;
        }
        for(String name:chosen){
            if(out.size()>=MAX)break;
            for(String[] power:powers)if(power.length>0&&power[0].equalsIgnoreCase(name)){out.add(power);break;}
        }
        return out;
    }
    /** Columns of the grid for this many tiles: every tile on one screen, as large as the screen allows. */
    public static int columns(int tiles,boolean wide){
        if(tiles<=0)return 1;
        if(wide)return tiles<=4?tiles:tiles<=10?5:tiles<=12?6:tiles<=15?5:tiles<=18?6:5;
        return tiles<=3?tiles:tiles<=8?4:tiles<=9?3:4;
    }
    public static int rows(int tiles,boolean wide){
        int columns=columns(tiles,wide);
        return tiles<=0?0:(tiles+columns-1)/columns;
    }
    /** The label of the button that opens the chooser. */
    public static String chooseLabel(List<String> chosen){
        return chosen==null||chosen.isEmpty()?"Choose the powers shown here (up to "+MAX+")":"Change powers ("+chosen.size()+" of "+MAX+" chosen)";
    }
    public static String key(int heroId){return String.format(Locale.ROOT,"hero-%d",Math.max(0,heroId));}
    public static List<String> none(){return Collections.emptyList();}
}
