package io.github.russianranger.cohclientinteractive;

import java.nio.charset.StandardCharsets;
import java.util.*;

/**
 * ConsolePort controller layer: the game bind file made from a scheme.
 *
 * Every COMMAND action gets one spare key chord from POOL; the file binds each pool chord to
 * its command and every unused pool chord to "nop", so a changed scheme never leaves an old
 * command behind. The game reads the file with /bind_load (<game folder>/keybinds.txt; the
 * guest links that name to the copy the app writes into the shared socket folder), and keeps
 * the binds with the hero. bindListLoad prefixes each line with "bind ", so the file has no
 * comments and no blank lines.
 *
 * The pool, in assignment order (the first commands get the chords that type nothing if the
 * chat line happens to be open):
 *   CTRL+F1-F12, SHIFT+F1-F12 except F10, CTRL+1-0, CTRL+letters, SHIFT+letters.
 * Left out: every ALT chord (Windows' system menu, ALT+F4), SHIFT+F10 (context menu), SHIFT with
 * digits (the VNC server would lift Shift to make the digit), W A S D (held by the left stick:
 * a chord with a held key never reaches the game), CTRL+C/V/X/Z (edit shortcuts in text fields)
 * and CTRL+M (a carriage return: it would send an open chat line).
 * Chords use ControllerInput action names ("ControlLeft+F1"); ControllerBridge sends them.
 *
 * One more line, FIXED: the game's default profile binds Left Ctrl alone to "+alt2tray" (the
 * third tray shows while it is held), so every Ctrl chord would flash that tray and holding
 * jump would show it. The file binds LCTRL to "nop". Shift alone has no default bind.
 */
public final class CpBindFile {
    public static final String FILE_NAME="consoleport-keybinds.txt";
    static final List<String> POOL;
    /** Lines every generated file ends with (see the class comment). */
    static final List<String> FIXED=Collections.unmodifiableList(Arrays.asList("LCTRL \"nop\""));
    static {
        List<String> pool=new ArrayList<>();
        for(int i=1;i<=12;i++)pool.add("ControlLeft+F"+i);
        for(int i=1;i<=12;i++)if(i!=10)pool.add("ShiftLeft+F"+i);
        for(int i=1;i<=10;i++)pool.add("ControlLeft+Digit"+(i%10));
        for(char c='A';c<='Z';c++)if("WASDCVXZM".indexOf(c)<0)pool.add("ControlLeft+Key"+c);
        for(char c='A';c<='Z';c++)if("WASD".indexOf(c)<0)pool.add("ShiftLeft+Key"+c);
        POOL=Collections.unmodifiableList(pool);
    }
    private CpBindFile(){}

    /** The generated file and how to reach each command. */
    public static final class Result {
        /** command → chord (ControllerInput action names). */
        public final Map<String,String> chords;
        /** The file's lines, without line ends. */
        public final List<String> lines;
        /** Commands the pool could not take (the scheme uses more than POOL.size() different commands). */
        public final List<String> unassigned;
        Result(Map<String,String> chords,List<String> lines,List<String> unassigned){
            this.chords=Collections.unmodifiableMap(chords);this.lines=Collections.unmodifiableList(lines);this.unassigned=Collections.unmodifiableList(unassigned);
        }
        public String text(){StringBuilder b=new StringBuilder();for(String line:lines)b.append(line).append('\n');return b.toString();}
        public byte[] bytes(){return text().getBytes(StandardCharsets.US_ASCII);}
        /** The chord for an action id, or null when it is not a command or has no chord. */
        public String chordFor(String actionId){CpAction a=CpAction.find(actionId);return a==null||a.kind!=CpAction.Kind.COMMAND?null:chords.get(a.target);}
    }

    /** Commands in assignment order: sets none, LT, RT, LT+RT across the buttons, then the rings; each command once. */
    static List<String> commands(CpScheme scheme){
        LinkedHashSet<String> out=new LinkedHashSet<>();
        for(int set=0;set<CpScheme.SETS.size();set++)for(String button:CpScheme.BUTTONS)add(out,scheme.action(button,set));
        for(String ring:CpAction.RINGS)for(int i=0;i<CpScheme.RING_SIZE;i++)add(out,scheme.slice(ring,i));
        return new ArrayList<>(out);
    }
    private static void add(Set<String> out,String id){CpAction a=CpAction.find(id);if(a!=null&&a.kind==CpAction.Kind.COMMAND)out.add(a.target);}

    public static Result generate(CpScheme scheme){
        List<String> commands=commands(scheme);
        Map<String,String> chords=new LinkedHashMap<>();List<String> unassigned=new ArrayList<>();
        for(int i=0;i<commands.size();i++){if(i<POOL.size())chords.put(commands.get(i),POOL.get(i));else unassigned.add(commands.get(i));}
        Map<String,String> byChord=new HashMap<>();for(Map.Entry<String,String> e:chords.entrySet())byChord.put(e.getValue(),e.getKey());
        List<String> lines=new ArrayList<>();
        for(String chord:POOL){
            String command=byChord.getOrDefault(chord,"nop");
            if(!safeCommand(command))throw new IllegalArgumentException("Refused bind command: "+command);
            lines.add(cohKey(chord)+" \""+command+"\"");
        }
        lines.addAll(FIXED);
        return new Result(chords,lines,unassigned);
    }
    /** Nothing that could end the quoted command or chain another one ($$). */
    static boolean safeCommand(String command){
        if(command==null||command.isEmpty()||command.length()>80)return false;
        for(int i=0;i<command.length();i++){char c=command.charAt(i);if(c<0x20||c>0x7e||c=='"'||c=='$'||c=='\\'||c==';')return false;}
        return true;
    }
    /** "ControlLeft+F1" → "CTRL+F1", "ShiftLeft+KeyQ" → "SHIFT+Q", "ControlLeft+Digit1" → "CTRL+1" (the game's key names, uiKeybind.c). */
    static String cohKey(String chord){
        String[] atoms=chord.split("\\+");
        if(atoms.length!=2)throw new IllegalArgumentException(chord);
        String mod=atoms[0].equals("ControlLeft")?"CTRL":atoms[0].equals("ShiftLeft")?"SHIFT":null;
        String key=atoms[1];
        if(key.matches("Key[A-Z]"))key=key.substring(3);
        else if(key.matches("Digit[0-9]"))key=key.substring(5);
        else if(!key.matches("F([1-9]|1[0-2])"))key=null;
        if(mod==null||key==null)throw new IllegalArgumentException(chord);
        return mod+"+"+key;
    }
}
