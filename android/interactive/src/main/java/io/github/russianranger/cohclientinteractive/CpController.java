package io.github.russianranger.cohclientinteractive;

import android.app.Activity;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.view.View;
import android.widget.FrameLayout;
import android.widget.Toast;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.*;

/**
 * ConsolePort controller layer: the wiring ClientActivity keeps (one field and a few calls).
 *
 *  - Owns the CpInput that ControllerManager routes the buttons to while the mode is on, and
 *    the CpHudView drawn over the game.
 *  - Loads and saves consoleport.json in the app's files folder (a refused file leaves the
 *    defaults active and says why, like controller.json).
 *  - Writes the bind file into the shared socket folder (files/s, the guest's /presentation-socket;
 *    it never creates that folder: the launch makes it with mode 0700) and asks the activity to
 *    type /bind_load once per session when the hero is in the world, and again after Save.
 *  - While the game is in front, reads the game's state (client patch 0140) from the same
 *    folder on a background thread every POLL_MS and hands it to the HUD and to CpInput. It
 *    says whether a hero is in the world (else the buttons are pointer buttons, CpInput.setMenus)
 *    and which hero: the binds load again when another hero enters in the same session. Without
 *    that file (the option was off at Play) the guest's word that the hero is connected decides.
 *  - 0.13.100: reads the game's pictures the state names (CpIconStore) on the same thread and
 *    gives them to the HUD; tells CpInput what the game says of the stick's mouse look and
 *    when its chords can be taken (the hero's binds were loaded LOOK_AFTER_LOAD_MS ago: the app
 *    types /bind_load for about three seconds); passes the parked pointer to the game view.
 *  - 14.0.1: the bind file is written as soon as the launch has made the shared folder, because
 *    the game now loads it itself the moment a hero enters the world (client patch 0144; the
 *    state's "binds" line names that hero). The app then types nothing and the look chords are
 *    taken at once; /bind_load is still typed after Save, and for a game without that line.
 *    The scheme's start mode and speed go to the next launch (Host.entryLook). CpHudEditor
 *    arranges the HUD on the game (showEditor).
 *  - 14.0.3: the game follows the bind file and names the one it has loaded (client patch 0146). With such
 *    a game nothing is typed, at entry or after Save: the commands wait (CpInput.setBindsReady) until the
 *    game names this scheme's file, and they rest while its chat line is open (setChatOpen). /bind_load
 *    is typed only for a game that does not say, or one that has not followed after CpFollow.GIVE_UP_MS.
 *  - 14.0.5: a layout for each hero (CpHeroSchemes). When the game names another hero than the one whose
 *    layout is in use, that hero's own layout is taken (else the default one), the bind file is written
 *    again and the game follows it as after a Save. Save with a hero in the world saves for that hero.
 */
final class CpController {
    interface Host {
        /** Type /bind_load into the game on the Commands tab's route and gate; false when it cannot now. */
        boolean loadBinds();
        /** Capture stops while the bindings dialog is open (ClientActivity's mappingsOpen). */
        void dialogOpened();
        void dialogClosed();
        /** Keep the on/off choice (ClientRuntime launch option, also passed to the guest). */
        void enabledChanged(boolean enabled);
        /** Mouse look: the game view parks its pointer at the middle and hides the cursor, or frees it. */
        void lookParked(boolean parked);
        /** Mouse look: the parked pointer's offset for the right stick's turn, and the beat. */
        void lookAim(float x,float y,int beat);
        /** 14.0.1: what the game does at a hero's entry in the next launch: 0 loads the binds, a speed also starts the mouse look. */
        void entryLook(int speed);
        /** 14.0.5: what the app calls the hero that is playing, or null (for the list of layouts only). */
        String heroName();
    }
    /** STALE_MS: the client writes its state at least every five seconds; an older file is one a client left behind. */
    static final long LOAD_RETRY_MS=5000,POLL_MS=150,STALE_MS=15000;
    /** After /bind_load was asked for: the look chords wait until it has been typed. A picture that could not be read is tried again. */
    static final long LOOK_AFTER_LOAD_MS=4500,PICTURE_RETRY_MS=2000,LOOK_FREE_MS=1700;
    static final int PICTURE_TRIES=5;
    private final Activity activity;
    private final FrameLayout root;
    private CpHudEditor editor;
    /** The session whose shared folder holds this scheme's bind file; the session/hero whose "binds" line was read. */
    private String bindsWrittenFor="",bindsSeenFor="";
    private final ControllerManager controller;
    private final File socketDir;
    private final CpHeroSchemes schemes;
    /** 14.0.5: the hero whose layout is in use (0: the default layout, for no hero in particular), and whether it is that hero's own. */
    private int schemeHero;
    private boolean schemeOwn;
    private final Host host;
    private final CpInput input;
    private final CpHudView hud;
    private final Handler main=new Handler(Looper.getMainLooper());
    private final ExecutorService reader=Executors.newSingleThreadExecutor(r->{Thread t=new Thread(r,"consoleport-hud");t.setDaemon(true);return t;});
    private boolean enabled,polling,dialogOpen,bindsDirty=true;
    private String loadedFor="",loadError="",seenSession="";
    private long nextLoadAttempt,loadedAt;
    /** 14.0.3: whether the game has this scheme's bind file (client patch 0146). */
    private final CpFollow follow=new CpFollow();
    /** Pictures being read, and the tries and next try of those that could not be read. */
    private final java.util.Set<String> picturesLoading=new java.util.HashSet<>();
    private final java.util.Map<String,long[]> pictureFailures=new java.util.HashMap<>();
    private byte[] shownBytes;
    private CpHudState game=CpHudState.EMPTY;
    /** 14.0.9: the state the game wrote last, for the second-screen companion (EMPTY without one). */
    CpHudState gameState(){return game;}
    /** The last hero the game named in this session (0: none yet). It stays while the state file is stale. */
    private int heroId;
    private final Runnable poll=new Runnable(){@Override public void run(){
        if(!polling)return;
        final File file=new File(socketDir,CpHudState.FILE_NAME);
        reader.execute(()->{
            final byte[] data=read(file);
            main.post(()->{if(polling)apply(data);});
        });
        main.postDelayed(this,POLL_MS);
    }};

    CpController(Activity activity,FrameLayout root,int hudIndex,ControllerManager controller,ControllerInput.Sink sink,File filesDir,Host host){
        this.activity=activity;this.root=root;this.controller=controller;this.host=host;
        schemes=new CpHeroSchemes(filesDir);socketDir=new File(filesDir,"s");
        input=new CpInput(sink,this::changed,SystemClock::uptimeMillis);
        input.setLook(new CpInput.Look(){
            @Override public void parked(boolean parked){host.lookParked(parked);}
            @Override public void aim(float x,float y,int beat){host.lookAim(x,y,beat);}
        });
        hud=new CpHudView(activity);hud.bind(input);hud.setVisibility(View.GONE);
        root.addView(hud,hudIndex,new FrameLayout.LayoutParams(-1,-1));
        CpHeroSchemes.Loaded loaded=schemes.load(0);
        CpScheme scheme=loaded.scheme;loadError=loaded.problem;
        input.configure(scheme);
        host.entryLook(scheme.look?scheme.lookSpeed:0);
    }
    String loadError(){return loadError;}
    boolean enabled(){return enabled;}

    /** On: ControllerManager routes the buttons here and the binds load at the next chance. */
    void setEnabled(boolean on){
        if(on==enabled)return;
        enabled=on;controller.consolePort(on?input:null);
        bindsDirty=true;nextLoadAttempt=0;
        if(!on){
            if(editor!=null)editor.close();
            hud.setVisibility(View.GONE);stopPolling();input.setMenus(false);
            // The game ends a look it hears nothing from within 1.5 s; the pointer stays at the middle until then.
            if(input.lookParked())main.postDelayed(()->{if(!enabled)input.lookReset();},LOOK_FREE_MS);
            else input.lookReset();
        }
        host.enabledChanged(on);
    }
    /** A finger came down on the game while the pointer was parked for mouse look. */
    void touched(){if(enabled)input.touched();}
    /** The hero a Save is for: the one the game says is in the world (0: none, the default layout is saved). */
    private int saveHero(){return game.gameKnown&&game.inGame&&game.heroId>0?game.heroId:0;}
    private String heroLabel(int hero){
        String name=hero>0&&hero==heroId?host.heroName():null;
        if(name==null||name.isEmpty())name=schemes.name(hero);
        return name==null||name.isEmpty()?"this hero":name;
    }
    private void saveScheme(CpScheme next)throws IOException{saveScheme(next,false);}
    /**
     * Save from either editor: the file, the scheme in use, the bind file, and the next launch's entry look.
     * 14.0.5: with a hero in the world the layout is saved for that hero (alsoDefault: and as the default
     * layout, which heroes without their own use); without one, as the default layout.
     */
    private void saveScheme(CpScheme next,boolean alsoDefault)throws IOException{
        int hero=saveHero();
        schemes.save(hero,hero>0?host.heroName():null,next);
        if(hero>0&&alsoDefault)schemes.save(0,null,next);
        // The default saved while no hero is in the world: a hero with its own layout gets that again at entry.
        schemeHero=hero;schemeOwn=hero>0;
        applyScheme(next);loadError="";
        Toast.makeText(activity,hero>0?"Controller layout saved for "+heroLabel(hero)+(alsoDefault?" and as the default layout.":"."):"Controller layout saved as the default layout.",Toast.LENGTH_SHORT).show();
    }
    /** The scheme in use, its bind file (the game follows it by itself, client patch 0146), and the next launch's entry look. */
    private void applyScheme(CpScheme next){
        input.configure(next);
        bindsDirty=true;nextLoadAttempt=0;bindsWrittenFor="";
        if(writeBinds())bindsWrittenFor=seenSession;
        host.entryLook(next.look?next.lookSpeed:0);
    }
    /** 14.0.5: the game named this hero: its own layout if it has one, else the default layout. */
    private void useHero(int hero){
        CpHeroSchemes.Loaded loaded=schemes.load(hero);
        schemeHero=hero;schemeOwn=loaded.own;
        if(!loaded.problem.isEmpty())loadError=loaded.problem;
        if(!loaded.scheme.toJson().equals(input.scheme().toJson()))applyScheme(loaded.scheme);
    }
    /** For a report or a test: the hero whose layout is in use and whether it is its own. */
    int schemeHero(){return schemeHero;}
    boolean schemeOwn(){return schemeOwn;}
    /** 14.0.1: arrange the HUD on the game (CpHudEditor). The buttons rest while it is open, like the dialog. */
    void showEditor(){
        if(dialogOpen||editor!=null)return;
        if(!enabled){Toast.makeText(activity,"Tick \"ConsolePort-style controller\" first.",Toast.LENGTH_SHORT).show();return;}
        dialogOpen=true;host.dialogOpened();
        try{
            editor=new CpHudEditor(activity,root,hud,new CpHudEditor.Host(){
                @Override public void save(CpScheme next,boolean alsoDefault)throws IOException{saveScheme(next,alsoDefault);}
                @Override public int hero(){return saveHero();}
                @Override public String heroName(){return heroLabel(saveHero());}
                @Override public boolean ownLayout(){int hero=saveHero();return hero>0&&schemes.hasOwn(hero);}
                @Override public java.util.List<CpHeroSchemes.Entry> copies(){return schemes.others(saveHero());}
                @Override public CpScheme copy(int hero){return schemes.load(hero).scheme;}
                @Override public void closed(){editor=null;dialogOpen=false;hud.setAlpha(input.scheme().opacity);host.dialogClosed();}
                @Override public CpHudState state(){return game;}
            });
            editor.open(input.scheme());
        }catch(RuntimeException failure){
            editor=null;dialogOpen=false;hud.endEdit();host.dialogClosed();
            Toast.makeText(activity,"Could not open the HUD arranger.",Toast.LENGTH_SHORT).show();
        }
    }
    boolean editing(){return editor!=null;}
    void showDialog(){
        if(dialogOpen)return;
        dialogOpen=true;host.dialogOpened();
        try{
            new CpBindingsDialog(activity,input.scheme(),this::saveScheme,()->{dialogOpen=false;host.dialogClosed();}).show();
        }catch(RuntimeException failure){
            dialogOpen=false;host.dialogClosed();
            Toast.makeText(activity,"Could not open the ConsolePort bindings.",Toast.LENGTH_SHORT).show();
        }
    }

    /**
     * From ClientActivity.refreshConsolePort (every 32 ms input tick).
     * session: the session shown; commandReady: /bind_load may be typed now (FPS buttons' gate);
     * inFront: a game session is in front with the menu closed; world: the guest says the hero
     * is connected (used until the game's own state file says where the hero is).
     */
    void refresh(String session,boolean commandReady,boolean inFront,boolean world){
        if(!session.equals(seenSession)){   // another client: nothing is known yet
            seenSession=session;game=CpHudState.EMPTY;shownBytes=null;heroId=0;bindsSeenFor="";follow.reset();
            hud.clearPictures();picturesLoading.clear();pictureFailures.clear();input.lookReset();
        }
        // 14.0.5: another hero than the one whose layout is in use: that hero's layout (not under an open editor).
        if(enabled&&!dialogOpen&&heroId>0&&heroId!=schemeHero)useHero(heroId);
        // 14.0.1: the bind file is there before a hero is: the game loads it at the hero's entry (client patch 0144).
        if(enabled&&!session.isEmpty()&&!session.equals(bindsWrittenFor)&&writeBinds())bindsWrittenFor=session;
        boolean arranging=editor!=null;
        boolean live=enabled&&inFront&&!dialogOpen&&!session.isEmpty();
        boolean show=arranging||live&&input.scheme().hud;
        if(show!=(hud.getVisibility()==View.VISIBLE))hud.setVisibility(show?View.VISIBLE:View.GONE);
        if(!arranging&&hud.getAlpha()!=input.scheme().opacity)hud.setAlpha(input.scheme().opacity);
        // The state is read whether or not the HUD is drawn: the buttons depend on it too. The arranger
        // keeps reading it (the hero's powers and their pictures) while its own menus are in front.
        if(live||arranging&&enabled&&!session.isEmpty())startPolling();else stopPolling();
        boolean inGame=game.gameKnown?game.inGame:world;
        input.setMenus(enabled&&!inGame);
        long uptime=SystemClock.uptimeMillis();
        // 14.0.3 (client patch 0146): the game reads the bind file again by itself when it changes and says which
        // file it has. Its word decides: the chords go out once it names this scheme's file, and nothing is typed.
        // (Until 14.0.2 a Save changed the chords at once and typed /bind_load; when that did not arrive whole the
        // game kept the old binds for the new chords and the chat line stayed open.)
        String hero=session+"/"+heroId;
        follow.step(enabled&&inGame&&!session.isEmpty()&&game.bindsFileKnown&&game.bindsHero>0&&game.bindsHero==heroId,hero,game.bindsFile,input.binds().hash(),live,uptime);
        boolean follows=follow.follows,matched=follow.matched;
        // The file is written at Save and when the launch made the folder; again if the game still names another.
        if(follow.rewrite&&writeBinds())bindsWrittenFor=session;
        if(follow.gaveUpNow){bindsDirty=true;nextLoadAttempt=0;}
        if(matched){loadedFor=hero;bindsDirty=false;}
        input.setBindsReady(!follows||matched);
        input.setChatOpen(enabled&&inGame&&game.chat);
        // Mouse look: its chords are binds, so they wait for this hero's binds (without the game's word: for /bind_load to be typed out).
        input.setLookReady(follows?matched:enabled&&inGame&&!session.isEmpty()&&!bindsDirty&&hero.equals(loadedFor)&&uptime-loadedAt>=LOOK_AFTER_LOAD_MS);
        input.setLookReport(game.lookKnown,game.look);
        if(!enabled||session.isEmpty()||!commandReady||!inGame||follows)return;
        // Once for each hero that enters the world in this session (the game keeps binds with the hero).
        // The last hero named counts: while a zone loads the client writes no state for longer than
        // STALE_MS, and that pause must not read as another hero and type /bind_load again.
        String key=session+"/"+heroId;
        if(key.equals(loadedFor)&&!bindsDirty)return;
        long now=SystemClock.uptimeMillis();
        if(now<nextLoadAttempt)return;
        nextLoadAttempt=now+LOAD_RETRY_MS;          // a refused or failed attempt waits before the next
        if(!writeBinds())return;
        if(host.loadBinds()){loadedFor=key;bindsDirty=false;loadedAt=now;}
    }
    /** The generated file in the shared folder; false while that folder does not exist (no launch yet). */
    boolean writeBinds(){
        if(!socketDir.isDirectory())return false;
        try{CpScheme.writeAtomic(new File(socketDir,CpBindFile.FILE_NAME),input.binds().bytes());return true;}
        catch(IOException failure){return false;}
    }
    private void startPolling(){if(!polling){polling=true;main.post(poll);}}
    private void stopPolling(){
        if(!polling)return;
        // The last game line stays (the hero is where he was while the menu is open); the rest is redrawn from the next read.
        polling=false;main.removeCallbacks(poll);shownBytes=null;
        hud.setState(CpHudState.EMPTY);input.setDialogOpen(false);
    }
    /** The file's bytes; null when no client is writing it (absent, or older than STALE_MS) or it cannot be read. */
    private static byte[] read(File file){
        long length=file.length(),modified=file.lastModified();
        if(!file.isFile()||length<=0||length>CpHudState.MAX_BYTES||modified<=0||System.currentTimeMillis()-modified>STALE_MS)return null;
        byte[] data=new byte[(int)length];
        try(DataInputStream in=new DataInputStream(new FileInputStream(file))){in.readFully(data);}
        catch(IOException failure){return null;}
        return data;
    }
    private void apply(byte[] data){
        CpHudState next=data==null?null:java.util.Arrays.equals(data,shownBytes)?game:CpHudState.parse(data);
        if(next==null){
            // No state from the game (the option was off at Play, or its client is gone): the guest's word decides again.
            if(shownBytes!=null||game!=CpHudState.EMPTY){shownBytes=null;game=CpHudState.EMPTY;hud.setState(game);input.setDialogOpen(false);}
            return;
        }
        // Compared by content, not by the file's counter: each client starts counting again.
        if(next==game&&shownBytes!=null)return;
        shownBytes=data;game=next;hud.setState(next);input.setDialogOpen(next.dialog);
        if(next.gameKnown&&next.heroId>0)heroId=next.heroId;
        // 14.0.1: the game says it loaded the bind file itself when this hero entered. When that file was
        // this scheme's (written for this session, nothing saved since), there is nothing to type and
        // nothing to wait for. Read once per hero: a Save afterwards types /bind_load as before.
        String key=seenSession+"/"+heroId;
        if(next.bindsHero>0&&next.bindsHero==heroId&&!key.equals(bindsSeenFor)){
            bindsSeenFor=key;
            if(bindsDirty&&seenSession.equals(bindsWrittenFor)){
                loadedFor=key;bindsDirty=false;loadedAt=SystemClock.uptimeMillis()-LOOK_AFTER_LOAD_MS;
            }
        }
        loadPictures(next);
    }
    /** Reads, off the main thread, the pictures the state names and the HUD does not have yet. */
    private void loadPictures(CpHudState next){
        final String session=seenSession;long now=SystemClock.uptimeMillis();
        for(final String key:next.iconKeys()){
            if(hud.hasPicture(key)||picturesLoading.contains(key))continue;
            long[] failed=pictureFailures.get(key);
            if(failed!=null&&(failed[0]>=PICTURE_TRIES||now<failed[1]))continue;
            picturesLoading.add(key);
            reader.execute(()->{
                final CpIconStore.Icon icon=CpIconStore.read(socketDir,key);
                main.post(()->{
                    if(!session.equals(seenSession))return;          // another client since: its pictures are read anew
                    picturesLoading.remove(key);
                    if(icon!=null){pictureFailures.remove(key);hud.setPicture(key,icon);return;}
                    long[] record=pictureFailures.get(key);
                    if(record==null){record=new long[2];pictureFailures.put(key,record);}
                    record[0]++;record[1]=SystemClock.uptimeMillis()+PICTURE_RETRY_MS;
                });
            });
        }
    }
    private void changed(){hud.invalidate();}
    void close(){stopPolling();reader.shutdownNow();if(enabled)controller.consolePort(null);}
    /** For a report or a support question: what the scheme sends, in the file's own words. */
    String bindFileText(){return new String(input.binds().bytes(),StandardCharsets.US_ASCII);}
}
