package io.github.russianranger.cohclientinteractive;

/**
 * 0.13.95 (owner, 2026-11-30): the Commands tab. A button there types one chat command into the
 * game, the way "Save character / log out" types /quittologin, so the game's own chat is needed
 * less. The first three are for a supergroup base: /sgcreate with a name asked for first,
 * /enterbase and /exitbase. Only the lines made here reach the game: a fixed command, and for
 * /sgcreate a name that passed the rule below. No Android classes: the tests run this on a
 * desktop JVM (public, because one of them stands outside this package).
 */
public final class ClientCommands {
    public enum Command {
        CREATE_SUPERGROUP("create_supergroup","/sgcreate",true),
        ENTER_BASE("enter_base","/enterbase",false),
        EXIT_BASE("exit_base","/exitbase",false),
        /** 14.0.8 (owner, 2026-12-13): the hero's level, to try later powers and reach level 10 for a supergroup.
         *  The server takes /levelup_xp from the hero only with ARMPORT_LEVEL_COMMAND=1 (patch 0136). */
        SET_LEVEL("set_level","/levelup_xp",true),
        /** 14.0.9 (the second-screen companion): a power or an inspiration by the name the game shows (CpAction.nameProblem). */
        USE_POWER("use_power","/powexec_name",true),
        USE_INSPIRATION("use_inspiration","/inspexec_name",true),
        /** ConsolePort controller layer: the game reads keybinds.txt beside it (the app's generated binds). */
        LOAD_BINDS("load_binds","/bind_load",false);
        public final String safeName,chat;public final boolean takesName;
        Command(String safeName,String chat,boolean takesName){this.safeName=safeName;this.chat=chat;this.takesName=takesName;}
    }
    /** The game takes 3 to 63 characters (ValidateName, SG_NAME_LEN 64); the launcher stops at 32. */
    public static final int NAME_MIN=3,NAME_MAX=32;
    public static final int LEVEL_MIN=2,LEVEL_MAX=50;
    private ClientCommands(){}

    /** null when the level is a plain number from LEVEL_MIN to LEVEL_MAX, else what is wrong. */
    public static String levelProblem(String level){
        String wrong="The level is a number from "+LEVEL_MIN+" to "+LEVEL_MAX+".";
        if(level==null||level.isEmpty()||level.length()>2)return wrong;
        for(int i=0;i<level.length();i++){char c=level.charAt(i);if(c<'0'||c>'9')return wrong;}
        if(level.charAt(0)=='0')return wrong;
        int value=Integer.parseInt(level);return value>=LEVEL_MIN&&value<=LEVEL_MAX?null:wrong;
    }
    /** null when the command can take this argument as typed, else what is wrong. */
    public static String argumentProblem(Command command,String argument){
        if(command==Command.USE_POWER||command==Command.USE_INSPIRATION)return CpAction.nameProblem(argument);
        return command==Command.SET_LEVEL?levelProblem(argument):supergroupNameProblem(argument);
    }

    /** null when the game's /sgcreate can take the name as typed, else what is wrong. */
    public static String supergroupNameProblem(String name){
        if(name==null||name.length()<NAME_MIN||name.length()>NAME_MAX)return "The supergroup name needs "+NAME_MIN+" to "+NAME_MAX+" characters.";
        for(int i=0;i<name.length();i++){char c=name.charAt(i);
            if(!(c>='A'&&c<='Z'||c>='a'&&c<='z'||c>='0'&&c<='9'||c==' '||c=='-'))return "The supergroup name can hold letters, digits, spaces and hyphens.";}
        if(name.charAt(0)==' '||name.charAt(name.length()-1)==' '||name.contains("  "))return "The supergroup name cannot start or end with a space, or hold two spaces in a row.";
        return null;
    }
    /** The chat line for a command, or null when it cannot be made (a missing or refused name, a name given to a command without one). */
    public static String line(Command command,String name){
        if(command==null)return null;
        if(!command.takesName)return name==null||name.isEmpty()?command.chat:null;
        return argumentProblem(command,name)==null?command.chat+" "+name:null;
    }
    /** Whether a chat line is one this class makes: what the transport checks again before it types. */
    public static boolean allowed(String line){
        if(line==null)return false;
        for(Command command:Command.values()){
            if(!command.takesName){if(line.equals(command.chat))return true;}
            else if(line.startsWith(command.chat+" ")&&argumentProblem(command,line.substring(command.chat.length()+1))==null)return true;
        }
        return false;
    }
    /** Status heading and text once the command has been typed. The launcher cannot read the game's chat. */
    public static String[] sent(Command command,String name){
        switch(command){
            case CREATE_SUPERGROUP:return new String[]{"Supergroup command sent","/sgcreate "+name+" was typed into the game. The game answers in its chat window only; if it made the supergroup, Enter base will work."};
            case USE_POWER:return new String[]{"Power used from the second screen",command.chat+" "+name+" was typed into the game."};
            case USE_INSPIRATION:return new String[]{"Inspiration used from the second screen",command.chat+" "+name+" was typed into the game."};
            case SET_LEVEL:return new String[]{"Level command sent","/levelup_xp "+name+" was typed into the game. The hero gets the experience of level "+name+"; visit a trainer to take each level and its powers. Nothing happens if the hero is already past that level's experience."};
            case ENTER_BASE:return new String[]{"Enter base sent","/enterbase was typed into the game. A loading screen follows while the base's server starts. Nothing happens if the hero has no supergroup."};
            case LOAD_BINDS:return new String[]{"Controller binds loaded","/bind_load was typed into the game. It reads the ConsolePort bind file; the game's chat says \"Keybinds loaded\" when it found it."};
            default:return new String[]{"Exit base sent","/exitbase was typed into the game. A loading screen follows, then the zone you came from. Nothing happens outside a base or mission."};
        }
    }
    /** Why a command's button is off before Play, or null when the launch allows it. */
    public static String unavailable(Command command,boolean supergroupBases){
        return command==Command.ENTER_BASE&&!supergroupBases?"Enter base needs the Test option \"Supergroup bases\" ticked before Play.":null;
    }
}
