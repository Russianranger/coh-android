package io.github.russianranger.cohclientinteractive;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.*;

/**
 * ConsolePort controller layer, 14.0.5: a controller layout for each hero (owner, 2026-12-09: "we
 * need a way to setup control templates per character. The current setup means it has to be
 * reconfigured every time there is a character change").
 *
 * consoleport.json stays the default layout: a hero without a layout of its own uses it. A hero
 * gets its own file, consoleport-hero-ID.json (ID: the hero's database id, which the game names
 * in its state file), the first time a layout is saved while that hero is in the world. The
 * names the app knew the heroes by are kept beside them (consoleport-heroes.txt, "ID name" a
 * line) for the arranger's "Copy from…" list only: which file a hero uses is decided by the id.
 * A hero that is deleted leaves its file; a new hero that gets the same id would use it.
 * No Android classes (desktop tests).
 */
public final class CpHeroSchemes {
    public static final String NAMES_FILE="consoleport-heroes.txt";
    public static final int MAX_HEROES=64,NAME_MAX=40;
    private final File dir;
    public CpHeroSchemes(File dir){this.dir=dir;}

    /** One layout that can be copied: hero 0 is the default layout. */
    public static final class Entry {
        public final int hero;public final String label;
        Entry(int hero,String label){this.hero=hero;this.label=label;}
    }
    /** What a hero uses: the scheme, whether it is the hero's own, and why a saved file was refused ("" when none was). */
    public static final class Loaded {
        public final CpScheme scheme;public final boolean own;public final String problem;
        Loaded(CpScheme scheme,boolean own,String problem){this.scheme=scheme;this.own=own;this.problem=problem;}
    }

    public File defaultFile(){return new File(dir,CpScheme.FILE_NAME);}
    public File heroFile(int hero){return new File(dir,"consoleport-hero-"+hero+".json");}
    public boolean hasOwn(int hero){return hero>0&&heroFile(hero).isFile();}

    /** The hero's own layout, else the default layout, else the built-in one. A refused file is left where it is. */
    public Loaded load(int hero){
        String problem="";
        if(hero>0){
            try{CpScheme own=CpScheme.load(heroFile(hero));if(own!=null)return new Loaded(own,true,"");}
            catch(IOException|RuntimeException failure){problem="This hero's saved controller layout could not be loaded: "+failure.getMessage();}
        }
        try{CpScheme saved=CpScheme.load(defaultFile());if(saved!=null)return new Loaded(saved,false,problem);}
        catch(IOException|RuntimeException failure){if(problem.isEmpty())problem="Saved ConsolePort bindings could not be loaded: "+failure.getMessage();}
        return new Loaded(CpScheme.defaults(),false,problem);
    }
    /** hero 0: the default layout. name: what the app calls the hero now (null or empty: not known). */
    public void save(int hero,String name,CpScheme scheme)throws IOException{
        if(hero<=0){scheme.save(defaultFile());return;}
        scheme.save(heroFile(hero));
        remember(hero,name);
    }
    /** The hero uses the default layout again. */
    public void forget(int hero)throws IOException{
        File file=heroFile(hero);
        if(hero>0&&file.exists()&&!file.delete())throw new IOException("Could not remove "+file.getName());
    }
    /** The layouts another one can be copied from: the default first, then every other hero's own, by id. */
    public List<Entry> others(int hero){
        List<Entry> out=new ArrayList<>();
        if(hero>0)out.add(new Entry(0,"The default layout"));
        Map<Integer,String> names=names();
        File[] files=dir.listFiles();
        List<Integer> ids=new ArrayList<>();
        if(files!=null)for(File file:files){
            String n=file.getName();
            if(!file.isFile()||!n.startsWith("consoleport-hero-")||!n.endsWith(".json"))continue;
            try{int id=Integer.parseInt(n.substring("consoleport-hero-".length(),n.length()-".json".length()));if(id>0&&id!=hero&&n.equals(heroFile(id).getName()))ids.add(id);}
            catch(NumberFormatException ignored){}
        }
        Collections.sort(ids);
        for(int id:ids){String name=names.get(id);out.add(new Entry(id,name==null?"Hero "+id:name));}
        return out;
    }
    /** The name kept for a hero, or null. */
    public String name(int hero){return names().get(hero);}
    public void remember(int hero,String name){
        if(hero<=0||name==null)return;
        String clean=name.replaceAll("[\\p{Cntrl}]"," ").trim();
        if(clean.isEmpty())return;
        if(clean.length()>NAME_MAX)clean=clean.substring(0,NAME_MAX);
        Map<Integer,String> names=names();
        if(clean.equals(names.get(hero)))return;
        names.remove(hero);
        if(names.size()>=MAX_HEROES)names.remove(names.keySet().iterator().next());
        names.put(hero,clean);
        StringBuilder text=new StringBuilder();
        for(Map.Entry<Integer,String> e:names.entrySet())text.append(e.getKey()).append(' ').append(e.getValue()).append('\n');
        try{CpScheme.writeAtomic(new File(dir,NAMES_FILE),text.toString().getBytes(StandardCharsets.UTF_8));}
        catch(IOException ignored){/* the list shows "Hero ID" */}
    }
    private Map<Integer,String> names(){
        Map<Integer,String> names=new LinkedHashMap<>();
        File file=new File(dir,NAMES_FILE);
        if(!file.isFile()||file.length()>16*1024)return names;
        byte[] data=new byte[(int)file.length()];
        try(DataInputStream in=new DataInputStream(new FileInputStream(file))){in.readFully(data);}
        catch(IOException failure){return names;}
        for(String line:new String(data,StandardCharsets.UTF_8).split("\n")){
            int space=line.indexOf(' ');
            if(space<=0)continue;
            try{int id=Integer.parseInt(line.substring(0,space));String name=line.substring(space+1).trim();
                if(id>0&&!name.isEmpty()&&name.length()<=NAME_MAX&&names.size()<MAX_HEROES)names.put(id,name);}
            catch(NumberFormatException ignored){}
        }
        return names;
    }
}
