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
 *  - While the HUD shows, reads the game's HUD state (client patch 0140) from the same folder
 *    on a background thread every POLL_MS and hands it to the HUD and to CpInput.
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
    }
    static final long LOAD_RETRY_MS=5000,POLL_MS=150;
    private final Activity activity;
    private final ControllerManager controller;
    private final File schemeFile,socketDir;
    private final Host host;
    private final CpInput input;
    private final CpHudView hud;
    private final Handler main=new Handler(Looper.getMainLooper());
    private final ExecutorService reader=Executors.newSingleThreadExecutor(r->{Thread t=new Thread(r,"consoleport-hud");t.setDaemon(true);return t;});
    private boolean enabled,polling,dialogOpen,bindsDirty=true;
    private String loadedSession="",loadError="";
    private long nextLoadAttempt;
    private int shownSeq=-1;
    private final Runnable poll=new Runnable(){@Override public void run(){
        if(!polling)return;
        final File file=new File(socketDir,CpHudState.FILE_NAME);
        reader.execute(()->{
            CpHudState next=read(file);
            main.post(()->{if(polling)apply(next);});
        });
        main.postDelayed(this,POLL_MS);
    }};

    CpController(Activity activity,FrameLayout root,int hudIndex,ControllerManager controller,ControllerInput.Sink sink,File filesDir,Host host){
        this.activity=activity;this.controller=controller;this.host=host;
        schemeFile=new File(filesDir,CpScheme.FILE_NAME);socketDir=new File(filesDir,"s");
        input=new CpInput(sink,this::changed,SystemClock::uptimeMillis);
        hud=new CpHudView(activity);hud.bind(input);hud.setVisibility(View.GONE);
        root.addView(hud,hudIndex,new FrameLayout.LayoutParams(-1,-1));
        CpScheme scheme=CpScheme.defaults();
        try{CpScheme saved=CpScheme.load(schemeFile);if(saved!=null)scheme=saved;}
        catch(IOException|RuntimeException failure){loadError="Saved ConsolePort bindings could not be loaded: "+failure.getMessage();}
        input.configure(scheme);
    }
    String loadError(){return loadError;}
    boolean enabled(){return enabled;}

    /** On: ControllerManager routes the buttons here and the binds load at the next chance. */
    void setEnabled(boolean on){
        if(on==enabled)return;
        enabled=on;controller.consolePort(on?input:null);
        bindsDirty=true;nextLoadAttempt=0;
        if(!on){hud.setVisibility(View.GONE);stopPolling();}
        host.enabledChanged(on);
    }
    void showDialog(){
        if(dialogOpen)return;
        dialogOpen=true;host.dialogOpened();
        try{
            new CpBindingsDialog(activity,input.scheme(),next->{
                next.save(schemeFile);input.configure(next);loadError="";
                bindsDirty=true;nextLoadAttempt=0;writeBinds();
            },()->{dialogOpen=false;host.dialogClosed();}).show();
        }catch(RuntimeException failure){
            dialogOpen=false;host.dialogClosed();
            Toast.makeText(activity,"Could not open the ConsolePort bindings.",Toast.LENGTH_SHORT).show();
        }
    }

    /**
     * From ClientActivity.refreshConsolePort (every 32 ms input tick).
     * session: the session shown; commandReady: /bind_load may be typed now (FPS buttons' gate);
     * hudVisible: a game session is in front with the menu closed.
     */
    void refresh(String session,boolean commandReady,boolean hudVisible){
        boolean show=enabled&&input.scheme().hud&&hudVisible&&!dialogOpen;
        if(show!=(hud.getVisibility()==View.VISIBLE))hud.setVisibility(show?View.VISIBLE:View.GONE);
        if(hud.getAlpha()!=input.scheme().opacity)hud.setAlpha(input.scheme().opacity);
        if(show&&!session.isEmpty())startPolling();else stopPolling();
        if(!enabled||session.isEmpty()||!commandReady)return;
        if(session.equals(loadedSession)&&!bindsDirty)return;
        long now=SystemClock.uptimeMillis();
        if(now<nextLoadAttempt)return;
        nextLoadAttempt=now+LOAD_RETRY_MS;          // a refused or failed attempt waits before the next
        if(!writeBinds())return;
        if(host.loadBinds()){loadedSession=session;bindsDirty=false;}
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
        polling=false;main.removeCallbacks(poll);shownSeq=-1;
        hud.setState(CpHudState.EMPTY);input.setDialogOpen(false);
    }
    private static CpHudState read(File file){
        if(!file.isFile()||file.length()>CpHudState.MAX_BYTES)return null;
        byte[] data=new byte[(int)file.length()];
        try(DataInputStream in=new DataInputStream(new FileInputStream(file))){in.readFully(data);}
        catch(IOException failure){return null;}
        return CpHudState.parse(data);
    }
    private void apply(CpHudState next){
        if(next==null||next.seq==shownSeq)return;
        shownSeq=next.seq;hud.setState(next);input.setDialogOpen(next.dialog);
    }
    private void changed(){hud.invalidate();}
    void close(){stopPolling();reader.shutdownNow();if(enabled)controller.consolePort(null);}
    /** For a report or a support question: what the scheme sends, in the file's own words. */
    String bindFileText(){return new String(input.binds().bytes(),StandardCharsets.US_ASCII);}
}
