package io.github.russianranger.cohclientinteractive;

/**
 * ConsolePort controller layer, 14.0.3: whether the game has the bind file this scheme's chords
 * were made from.
 *
 * Owner, 2026-12-08, 14.0.2 on the Thor, after Save in the HUD arranger: "the controls mess up,
 * the mouse doesnt engage mouse look, the chat box continuously gets typed into, its like thw
 * controls shift". CpBindFile gives the scheme's commands their chords in the layout's order, so
 * a changed layout moves commands to other chords. Until 14.0.2 a Save used the new chords at
 * once and typed /bind_load into the game's chat line for the game to follow; nothing said
 * whether it had. When it had not, every button ran what the old file had on its new chord, and
 * a chat line left open took the chords' letters.
 *
 * Client patch 0146: the game reads the bind file again by itself when its bytes change and
 * names the file it has loaded (CpHudState.bindsFile, CpBindFile.hash). This class keeps the
 * rule CpController applies every refresh:
 *   - capable: the game names a loaded file for the hero in the world. Then its word decides:
 *     the commands and the look chords go out only while it names this scheme's file (matched),
 *     and nothing is typed.
 *   - while it names another file and the state is being read, the bind file is written again
 *     every REWRITE_MS (a write that failed at Save), and after GIVE_UP_MS the wait ends for
 *     this hero in this session: the layer goes back to typing /bind_load (gaveUpNow, once).
 * No Android classes (desktop tests).
 */
final class CpFollow {
    static final long REWRITE_MS=5000,GIVE_UP_MS=12000;
    private long since,nextWrite;
    private String gaveUp="";
    /** After step(): the game's word decides; it names this scheme's file; write the file again now; the wait was given up in this step. */
    boolean follows,matched,rewrite,gaveUpNow;

    /** Another session: nothing is known. */
    void reset(){since=0;nextWrite=0;gaveUp="";follows=false;matched=false;rewrite=false;gaveUpNow=false;}
    /** hero: session and hero id; live: the game's state is being read now (not while the menu is open). */
    void step(boolean capable,String hero,int gameFile,int schemeFile,boolean live,long now){
        rewrite=false;gaveUpNow=false;
        follows=capable&&hero!=null&&!hero.equals(gaveUp);
        matched=follows&&gameFile==schemeFile;
        if(!follows||matched||!live){since=0;return;}
        if(since==0){since=now;nextWrite=now+REWRITE_MS;return;}
        if(now>=nextWrite){nextWrite=now+REWRITE_MS;rewrite=true;}
        if(now-since>=GIVE_UP_MS){gaveUp=hero;follows=false;gaveUpNow=true;rewrite=false;since=0;}
    }
}
