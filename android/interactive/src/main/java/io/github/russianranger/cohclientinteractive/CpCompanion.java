package io.github.russianranger.cohclientinteractive;

import android.app.Activity;
import android.app.Presentation;
import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.RectF;
import android.graphics.Typeface;
import android.hardware.display.DisplayManager;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.Display;
import android.view.GestureDetector;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.ScaleGestureDetector;
import android.view.View;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import java.io.DataInputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * The second-screen companion (14.0.9; owner, 2026-12-14: "a second screen companion ... with
 * either maps, controller settings, list of powers, enhancements, inspirations, etc. If it can
 * activate inspirations and such even better. Make sure the second screen can be toggled so if I
 * switch to a single screen device it doesn't cause issues").
 *
 * A panel on another display of the device, when there is one and the option on the Controller
 * tab is ticked. It never takes the keyboard or the controller from the game (its window is not
 * focusable); it only answers touches. Without a second display, or with the option off, nothing
 * of it exists. What it shows comes from two small files the game writes beside each other: the
 * controller's state file (CpHudState: powers, inspirations) and the companion's own
 * (CpCompanionState: map, enhancements, salvage, recipes). Both need the ConsolePort-style
 * controller ticked at Play, because that is what makes the game write them.
 *
 * A power or an inspiration is used by its name: the game's own command, checked as the Commands
 * tab checks it (ClientCommands.USE_POWER / USE_INSPIRATION), handed to the game in a small file
 * it reads five times a second (14.0.11; typed into the chat line until 14.0.10).
 */
final class CpCompanion implements DisplayManager.DisplayListener {
    interface Host {
        /** The controller's state as the game last wrote it (CpHudState.EMPTY without one). */
        CpHudState hud();
        /** Type a command of the Commands tab's kind; false when it cannot be sent now. */
        boolean send(ClientCommands.Command command,String name);
        /** Open the bindings list, or the HUD arranger, on the game's own screen. */
        void openBindings();
        void openArranger();
    }
    static final String PREFERENCE="second-screen-companion";
    /** 14.0.11 (client patch 0150): exists while the panel shows, so the game gathers the companion's file only then. */
    static final String WANTED_FILE="consoleport-companion-on";
    /** 14.0.11: one line the game reads, removes and runs five times a second: a tap on a power or an inspiration. */
    static final String COMMAND_FILE="consoleport-command.txt";
    static final long POLL_MS=500,STALE_MS=15000;
    // 14.0.10: the game's own window colours and lettering (ClientActivity.cohPill, cohFace).
    static final int YELLOW=0xffffd83a,INK=0xff04101f,NIGHT=0xff050d1a,TEXT=0xffddeaf5;
    private static final String[] TABS={"Powers","Inspirations","Map","Items","Controller"};

    private final Activity activity;
    private final File folder;
    private final Host host;
    private final DisplayManager displays;
    private final Handler main=new Handler(Looper.getMainLooper());
    private final ExecutorService reader=Executors.newSingleThreadExecutor();
    private final Map<String,Bitmap> pictures=new HashMap<>();
    private final java.util.Set<String> loading=new java.util.HashSet<>();
    private boolean started,enabled,polling;
    private Panel panel;
    private int tab;
    private CpCompanionState state=CpCompanionState.EMPTY;
    private byte[] shownBytes;
    private String shownSignature="";
    private Bitmap mapBitmap;private String mapKey;
    private String note="";
    /** 14.0.21: the Powers page shows the powers the player chose for the hero (CpCompanionPowers); true while they are being chosen. */
    private boolean choosing;
    static final String POWERS_PREFERENCES="second-screen-powers";
    private List<String> chosenPowers(int heroId){
        return CpCompanionPowers.parse(activity.getSharedPreferences(POWERS_PREFERENCES,Context.MODE_PRIVATE).getString(CpCompanionPowers.key(heroId),""));
    }
    private void togglePower(int heroId,String name){
        List<String> next=CpCompanionPowers.toggle(chosenPowers(heroId),name);
        activity.getSharedPreferences(POWERS_PREFERENCES,Context.MODE_PRIVATE).edit().putString(CpCompanionPowers.key(heroId),CpCompanionPowers.text(next)).apply();
    }

    CpCompanion(Activity activity,File folder,Host host){
        this.activity=activity;this.folder=folder;this.host=host;
        wanted(false);      // a marker left by a launch Android ended
        displays=(DisplayManager)activity.getSystemService(Context.DISPLAY_SERVICE);
        enabled=enabled(activity);
    }
    static boolean enabled(Context context){
        return context.getSharedPreferences("client-launch-options",Context.MODE_PRIVATE).getBoolean(PREFERENCE,false);
    }
    boolean enabled(){return enabled;}
    /** Another display that is on and that an app may draw on, or null (a single-screen device). */
    Display secondDisplay(){
        if(displays==null)return null;
        int own=activity.getWindowManager().getDefaultDisplay().getDisplayId();
        try{
            for(Display display:displays.getDisplays()){
                if(display==null||display.getDisplayId()==own||display.getState()==Display.STATE_OFF
                        ||(display.getFlags()&Display.FLAG_PRIVATE)!=0)continue;
                return display;
            }
        }catch(RuntimeException ignored){}
        return null;
    }
    boolean available(){return secondDisplay()!=null;}
    void setEnabled(boolean value){
        enabled=value;
        activity.getSharedPreferences("client-launch-options",Context.MODE_PRIVATE).edit().putBoolean(PREFERENCE,value).apply();
        refresh();
    }
    /** From the activity's onStart and onStop. */
    void start(){
        if(started)return;
        started=true;
        if(displays!=null)try{displays.registerDisplayListener(this,main);}catch(RuntimeException ignored){}
        refresh();
    }
    void stop(){
        if(!started)return;
        started=false;
        if(displays!=null)try{displays.unregisterDisplayListener(this);}catch(RuntimeException ignored){}
        hide();
    }
    void destroy(){stop();reader.shutdownNow();}
    @Override public void onDisplayAdded(int id){refresh();}
    @Override public void onDisplayRemoved(int id){refresh();}
    @Override public void onDisplayChanged(int id){}

    /** Show the panel when everything is there for it, else take it away. Never throws. */
    private void refresh(){
        Display display=started&&enabled?secondDisplay():null;
        if(display==null){hide();return;}
        if(panel!=null&&panel.getDisplay()!=null&&panel.getDisplay().getDisplayId()==display.getDisplayId()&&panel.isShowing())return;
        hide();
        try{
            panel=new Panel(activity,display);
            panel.show();
            wanted(true);
            polling=true;main.removeCallbacks(poll);main.post(poll);
        }catch(RuntimeException failure){
            // WindowManager.InvalidDisplayException and the like: this display takes no panel. The game goes on.
            panel=null;polling=false;
        }
    }
    /** The marker the game looks for; removed when the panel goes, so the game stops the work for it. */
    private void wanted(boolean on){
        File marker=new File(folder,WANTED_FILE);
        try{if(on){if(!marker.exists())marker.createNewFile();}else{marker.delete();new File(folder,COMMAND_FILE).delete();}}
        catch(IOException|RuntimeException ignored){}
    }
    /**
     * A tap on a power or an inspiration: the game's own command in a small file the game picks up
     * (until 14.0.10 it was typed into the chat line, which took a moment and needed the line free).
     * False when the name cannot be sent, no hero is in the world, or the last tap is still waiting.
     */
    private boolean tap(ClientCommands.Command command,String name,CpHudState hud){
        String line=ClientCommands.line(command,name);
        if(line==null||!line.startsWith("/")||hud==null||!hud.inGame)return false;
        File target=new File(folder,COMMAND_FILE),part=new File(folder,COMMAND_FILE+".part");
        if(target.exists())return false;
        try(java.io.FileOutputStream out=new java.io.FileOutputStream(part)){
            out.write((line.substring(1)+"\n").getBytes(java.nio.charset.StandardCharsets.US_ASCII));
        }catch(IOException|RuntimeException failure){part.delete();return false;}
        if(part.renameTo(target))return true;
        part.delete();return false;
    }
    private void hide(){
        wanted(false);
        polling=false;main.removeCallbacks(poll);
        Panel old=panel;panel=null;
        if(old!=null)try{old.dismiss();}catch(RuntimeException ignored){}
        shownSignature="";
    }

    private final Runnable poll=new Runnable(){@Override public void run(){
        if(!polling||panel==null)return;
        wanted(true);       // 14.0.12: again at every poll; a session start may clear or create the folder after the panel showed
        final File file=new File(folder,CpCompanionState.FILE_NAME);
        try{
            reader.execute(()->{
                final byte[] data=read(file,CpCompanionState.MAX_BYTES,true);
                main.post(()->{if(polling)apply(data);});
            });
        }catch(RuntimeException ignored){}
        main.postDelayed(this,POLL_MS);
    }};
    /** A small file's bytes, or null (absent, too long, stale when freshness is asked for, unreadable). */
    private static byte[] read(File file,int limit,boolean fresh){
        long length=file.length(),modified=file.lastModified();
        if(!file.isFile()||length<=0||length>limit||modified<=0||fresh&&System.currentTimeMillis()-modified>STALE_MS)return null;
        byte[] data=new byte[(int)length];
        try(DataInputStream in=new DataInputStream(new FileInputStream(file))){in.readFully(data);}
        catch(IOException failure){return null;}
        return data;
    }
    private void apply(byte[] data){
        if(panel==null)return;
        if(data==null){if(shownBytes!=null){shownBytes=null;state=CpCompanionState.EMPTY;}}
        else if(!java.util.Arrays.equals(data,shownBytes)){
            CpCompanionState next=CpCompanionState.parse(data);
            if(next!=null){shownBytes=data;state=next;}
        }
        wantMap();
        panel.update(false);
    }
    /** The zone map's picture, loaded once per zone off the main thread. */
    private void wantMap(){
        final String key=state.mapPicture;
        if(key==null){mapKey=null;mapBitmap=null;return;}
        if(key.equals(mapKey)||loading.contains("map:"+key))return;
        // 14.0.15 (review of 14.0.14): another zone's picture is asked for; the one shown belongs to the
        // zone just left. It is taken down now, not when (or if) the new one has been read, so the
        // hero's marker is never drawn on the wrong map.
        if(mapKey!=null&&!key.equals(mapKey)){mapKey=null;mapBitmap=null;if(panel!=null)panel.update(true);}
        loading.add("map:"+key);
        try{
            reader.execute(()->{
                byte[] data=read(new File(folder,CpIconStore.fileName(key)),CpIconStore.HEAD+CpIconStore.MAP_SIDE*CpIconStore.MAP_SIDE*4,false);
                CpIconStore.Icon icon=CpIconStore.parse(data,CpIconStore.MAP_SIDE);
                final Bitmap bitmap=icon==null?null:bitmapOf(icon);
                main.post(()->{
                    loading.remove("map:"+key);
                    if(bitmap!=null&&key.equals(state.mapPicture)){mapKey=key;mapBitmap=bitmap;if(panel!=null)panel.update(true);}
                });
            });
        }catch(RuntimeException ignored){loading.remove("map:"+key);}
    }
    private static Bitmap bitmapOf(CpIconStore.Icon icon){
        try{return Bitmap.createBitmap(icon.argb,icon.width,icon.height,Bitmap.Config.ARGB_8888);}
        catch(RuntimeException|OutOfMemoryError failure){return null;}
    }
    /** A power's or an inspiration's picture, or null while it is being read (the view is filled in when it arrives). */
    private Bitmap picture(final String key,final ImageView into){
        if(key==null||!CpIconStore.validKey(key))return null;
        Bitmap have=pictures.get(key);
        if(have!=null||loading.contains(key))return have;
        loading.add(key);
        try{
            reader.execute(()->{
                CpIconStore.Icon icon=CpIconStore.read(folder,key);
                final Bitmap bitmap=icon==null?null:bitmapOf(icon);
                main.post(()->{
                    loading.remove(key);
                    if(bitmap!=null){if(pictures.size()<400)pictures.put(key,bitmap);if(into!=null)into.setImageBitmap(bitmap);}
                });
            });
        }catch(RuntimeException ignored){loading.remove(key);}
        return null;
    }

    /** What decides whether a tab's views are built again (a list is not rebuilt under a finger for nothing). */
    private String signature(CpHudState hud){
        StringBuilder out=new StringBuilder().append(tab).append('|').append(note).append('|');
        switch(tab){
            case 0:
                out.append(choosing).append(hud.heroId).append(String.join(",",chosenPowers(hud.heroId))).append('|');
                for(String[] power:hud.powers())out.append(power[0]).append('/').append(power[2]).append(';');
                break;
            case 1:for(String[] insp:hud.inspirations())out.append(insp[0]).append(';');break;
            case 2:out.append(state.zone).append(state.mapPicture).append(mapBitmap!=null);break;
            case 3:
                for(CpCompanionState.Item item:state.boosts())out.append(item.first).append(item.name).append(';');
                for(CpCompanionState.Item item:state.slotted())out.append(item.power).append(item.first).append(item.name).append(';');
                for(CpCompanionState.Item item:state.salvage())out.append(item.first).append(item.name).append(';');
                for(CpCompanionState.Item item:state.recipes())out.append(item.first).append(item.name).append(';');
                break;
            default:break;
        }
        return out.append(hud.gameKnown).append(hud.inGame).append(state.inGame).toString();
    }

    private final class Panel extends Presentation {
        private LinearLayout root,content,grid;private final Button[] tabs=new Button[TABS.length];
        private MapView map;private TextView status;
        Panel(Context outer,Display display){super(outer,display);}
        @Override protected void onCreate(Bundle saved){
            super.onCreate(saved);
            if(getWindow()!=null)getWindow().addFlags(WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE|WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
            Context c=getContext();
            root=new LinearLayout(c);root.setOrientation(LinearLayout.VERTICAL);root.setBackgroundColor(NIGHT);root.setPadding(dp(8),dp(6),dp(8),dp(6));
            LinearLayout row=new LinearLayout(c);root.addView(row,new LinearLayout.LayoutParams(-1,-2));
            for(int i=0;i<TABS.length;i++){final int index=i;
                tabs[i]=bubble(TABS[i],()->{tab=index;note="";choosing=false;update(true);});
                LinearLayout.LayoutParams layout=new LinearLayout.LayoutParams(0,-2,1);layout.setMargins(dp(2),dp(2),dp(2),dp(2));row.addView(tabs[i],layout);
            }
            status=label("",12,false);root.addView(status,new LinearLayout.LayoutParams(-1,-2));
            ScrollView scroll=new ScrollView(c);content=new LinearLayout(c);content.setOrientation(LinearLayout.VERTICAL);
            scroll.addView(content,new ScrollView.LayoutParams(-1,-2));
            root.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));
            map=new MapView(c);map.setVisibility(View.GONE);root.addView(map,new LinearLayout.LayoutParams(-1,0,1));
            // 14.0.21: the chosen powers, all on one screen: a grid that takes the panel's height and never scrolls.
            grid=new LinearLayout(c);grid.setOrientation(LinearLayout.VERTICAL);grid.setVisibility(View.GONE);root.addView(grid,new LinearLayout.LayoutParams(-1,0,1));
            setContentView(root);
            update(true);
        }
        private int dp(int value){return Math.round(value*getContext().getResources().getDisplayMetrics().density);}
        private TextView label(String value,int size,boolean heading){
            TextView t=new TextView(getContext());t.setText(value);t.setTextSize(size);t.setTextColor(heading?ClientActivity.COH_HEADING:TEXT);
            t.setTypeface(ClientActivity.cohFace(heading));if(heading){t.setAllCaps(true);t.setLetterSpacing(0.06f);}t.setPadding(dp(2),dp(4),dp(2),dp(4));return t;
        }
        private android.graphics.drawable.Drawable pill(boolean lit,int radius){return ClientActivity.cohPill(lit,dp(radius),dp(2));}
        private Button bubble(String text,final Runnable click){
            Button b=new Button(getContext());b.setText(text);b.setAllCaps(false);b.setTextSize(14);b.setTextColor(ClientActivity.COH_TEXT);
            b.setTypeface(ClientActivity.cohFace(true));b.setBackground(pill(false,22));b.setStateListAnimator(null);
            b.setPadding(dp(8),dp(8),dp(8),dp(8));b.setMinHeight(dp(44));b.setMinimumHeight(dp(44));b.setOnClickListener(v->click.run());return b;
        }
        /** A picture over a name, as a tappable tile. */
        private View tile(String name,String key,final Runnable click){return tile(name,key,false,click);}
        /** 14.0.21: a tile of the grid: its picture takes whatever height the row has, so twenty fit one screen. */
        private View fitTile(String name,String key,final Runnable click){
            LinearLayout box=new LinearLayout(getContext());box.setOrientation(LinearLayout.VERTICAL);box.setGravity(Gravity.CENTER_HORIZONTAL);
            box.setBackground(pill(false,12));box.setPadding(dp(4),dp(4),dp(4),dp(4));
            ImageView image=new ImageView(getContext());image.setScaleType(ImageView.ScaleType.FIT_CENTER);
            Bitmap have=picture(key,image);if(have!=null)image.setImageBitmap(have);
            box.addView(image,new LinearLayout.LayoutParams(-1,0,1));
            TextView text=new TextView(getContext());text.setText(name);text.setTextSize(12);text.setTextColor(ClientActivity.COH_TEXT);text.setGravity(Gravity.CENTER);
            text.setTypeface(ClientActivity.cohFace(true));text.setMaxLines(2);text.setEllipsize(android.text.TextUtils.TruncateAt.END);
            box.addView(text,new LinearLayout.LayoutParams(-1,-2));
            box.setOnClickListener(v->click.run());return box;
        }
        private View tile(String name,String key,boolean lit,final Runnable click){
            LinearLayout box=new LinearLayout(getContext());box.setOrientation(LinearLayout.VERTICAL);box.setGravity(Gravity.CENTER_HORIZONTAL);
            box.setBackground(pill(lit,12));box.setPadding(dp(4),dp(6),dp(4),dp(6));
            ImageView image=new ImageView(getContext());Bitmap have=picture(key,image);if(have!=null)image.setImageBitmap(have);
            box.addView(image,new LinearLayout.LayoutParams(dp(44),dp(44)));
            TextView text=new TextView(getContext());text.setText(name);text.setTextSize(12);text.setTextColor(ClientActivity.COH_TEXT);text.setGravity(Gravity.CENTER);
            text.setTypeface(ClientActivity.cohFace(true));text.setMaxLines(2);box.addView(text,new LinearLayout.LayoutParams(-1,-2));
            box.setOnClickListener(v->click.run());return box;
        }
        private void tiles(List<View> views,int perRow){
            LinearLayout row=null;
            for(int i=0;i<views.size();i++){
                if(i%perRow==0){row=new LinearLayout(getContext());content.addView(row,new LinearLayout.LayoutParams(-1,-2));}
                LinearLayout.LayoutParams layout=new LinearLayout.LayoutParams(0,-2,1);layout.setMargins(dp(3),dp(3),dp(3),dp(3));row.addView(views.get(i),layout);
            }
            for(int i=views.size();row!=null&&i%perRow!=0;i++)row.addView(new View(getContext()),new LinearLayout.LayoutParams(0,1,1));
        }
        private void use(ClientCommands.Command command,String name){
            boolean sent=false,tapped=command==ClientCommands.Command.USE_POWER||command==ClientCommands.Command.USE_INSPIRATION;
            try{sent=tapped?tap(command,name,host.hud()):host.send(command,name);}catch(RuntimeException ignored){}
            String what=name!=null?name:command.chat;
            note=sent?"Sent: "+what:"Not now: "+what+(tapped?" (the hero must be in the game)":" (the hero must be in the game, with no menu or text entry open)");
            status.setText(note);
        }
        void update(boolean force){
            if(root==null)return;
            CpHudState hud;
            try{hud=host.hud();}catch(RuntimeException failure){hud=CpHudState.EMPTY;}
            if(hud==null)hud=CpHudState.EMPTY;
            if(tab==2)map.invalidate();
            String signature=signature(hud);
            if(!force&&signature.equals(shownSignature))return;
            shownSignature=signature;
            for(int i=0;i<tabs.length;i++)tabs[i].setBackground(pill(i==tab,22));
            content.removeAllViews();grid.removeAllViews();
            boolean powersGrid=tab==0&&!choosing;
            ((View)content.getParent()).setVisibility(tab==2||powersGrid?View.GONE:View.VISIBLE);map.setVisibility(tab==2?View.VISIBLE:View.GONE);
            grid.setVisibility(powersGrid?View.VISIBLE:View.GONE);
            boolean fed=hud.gameKnown||state!=CpCompanionState.EMPTY;
            status.setText(!note.isEmpty()?note:!fed?"Waiting for the game. The second screen needs \"ConsolePort-style controller\" ticked before Play."
                    :!(hud.inGame||state.inGame)?"No hero is in the game yet.":"");
            switch(tab){
                case 0:{
                    boolean wide=getContext().getResources().getDisplayMetrics().widthPixels>=dp(700);
                    final int heroId=hud.heroId;
                    final List<String> chosen=chosenPowers(heroId);
                    if(choosing){
                        // The chooser is a list and scrolls; the page itself (below) never does.
                        content.addView(bubble("Done ("+chosen.size()+" of "+CpCompanionPowers.MAX+" chosen)",()->{choosing=false;update(true);}));
                        content.addView(label("Tap a power to put it on the Powers page, up to "+CpCompanionPowers.MAX+"; tap it again to take it off. They are shown in the order you tap them.",12,false));
                        for(String set:hud.powerSets()){
                            content.addView(label(set.isEmpty()?"Powers":set,14,true));
                            List<View> views=new ArrayList<>();
                            for(final String[] power:hud.powersOf(set))views.add(tile(power[0],power[1],CpCompanionPowers.has(chosen,power[0]),()->{
                                if(!CpCompanionPowers.has(chosen,power[0])&&chosen.size()>=CpCompanionPowers.MAX)note=CpCompanionPowers.MAX+" powers are chosen. Take one off first.";
                                else{note="";togglePower(heroId,power[0]);}
                                update(true);
                            }));
                            tiles(views,wide?6:4);
                        }
                        if(hud.powers().isEmpty())content.addView(label("The hero's click and toggle powers appear here once it is in the game.",12,false));
                        break;
                    }
                    List<String[]> shown=CpCompanionPowers.shown(chosen,hud.powers());
                    int columns=CpCompanionPowers.columns(shown.size(),wide),rows=CpCompanionPowers.rows(shown.size(),wide);
                    for(int r=0;r<rows;r++){
                        LinearLayout row=new LinearLayout(getContext());grid.addView(row,new LinearLayout.LayoutParams(-1,0,1));
                        for(int c=0;c<columns;c++){
                            int index=r*columns+c;
                            LinearLayout.LayoutParams layout=new LinearLayout.LayoutParams(0,-1,1);layout.setMargins(dp(3),dp(3),dp(3),dp(3));
                            if(index>=shown.size()){row.addView(new View(getContext()),layout);continue;}
                            final String[] power=shown.get(index);
                            row.addView(fitTile(power[0],power[1],()->use(ClientCommands.Command.USE_POWER,power[0])),layout);
                        }
                    }
                    if(shown.isEmpty()){
                        TextView empty=label(hud.powers().isEmpty()?"The hero's click and toggle powers appear here. Tap one to use it."
                                :"None of the powers chosen for this hero is one it has now. Choose again below.",12,false);
                        grid.addView(empty,new LinearLayout.LayoutParams(-1,0,1));
                    }
                    grid.addView(bubble(CpCompanionPowers.chooseLabel(chosen),()->{choosing=true;note="";update(true);}),new LinearLayout.LayoutParams(-1,-2));
                    break;
                }
                case 1:{
                    List<View> views=new ArrayList<>();
                    for(final String[] insp:hud.inspirations())views.add(tile(insp[0],insp[1],()->use(ClientCommands.Command.USE_INSPIRATION,insp[0])));
                    if(views.isEmpty())content.addView(label("The inspirations the hero carries appear here. Tap one to use it.",12,false));
                    else{content.addView(label("Inspirations carried",14,true));tiles(views,getContext().getResources().getDisplayMetrics().widthPixels>=dp(700)?6:4);}
                    break;
                }
                case 3:{
                    section("Enhancements in the tray",state.boosts(),true);
                    List<CpCompanionState.Item> slotted=state.slotted();
                    if(!slotted.isEmpty())content.addView(label("Enhancements in powers",14,true));
                    String power=null;
                    for(CpCompanionState.Item item:slotted){
                        if(!item.power.equals(power)){power=item.power;content.addView(label(power,13,true));}
                        content.addView(label("    Level "+item.first+(item.second>0?"+"+item.second:"")+"  "+item.name,12,false));
                    }
                    section("Salvage",state.salvage(),false);
                    section("Recipes",state.recipes(),false);
                    if(state.boosts().isEmpty()&&slotted.isEmpty()&&state.salvage().isEmpty()&&state.recipes().isEmpty())
                        content.addView(label("Enhancements, salvage and recipes appear here once the hero has some. This list only shows them; slot and craft in the game.",12,false));
                    break;
                }
                case 4:{
                    content.addView(label("Controller",14,true));
                    content.addView(bubble("ConsolePort bindings (opens on the game screen)",()->{try{host.openBindings();}catch(RuntimeException ignored){}}));
                    content.addView(bubble("Arrange the controller HUD (on the game screen)",()->{try{host.openArranger();}catch(RuntimeException ignored){}}));
                    content.addView(label("Commands",14,true));
                    content.addView(bubble("Enter base",()->use(ClientCommands.Command.ENTER_BASE,null)));
                    content.addView(bubble("Exit base",()->use(ClientCommands.Command.EXIT_BASE,null)));
                    content.addView(label("This panel never takes the controller or the keyboard from the game. Untick \"Second-screen companion\" on the Controller tab to turn it off.",12,false));
                    break;
                }
                default:break;
            }
        }
        private void section(String title,List<CpCompanionState.Item> items,boolean levelled){
            if(items.isEmpty())return;
            content.addView(label(title+" ("+items.size()+")",14,true));
            for(CpCompanionState.Item item:items)
                content.addView(label(levelled?"Level "+item.first+(item.second>0?"+"+item.second:"")+"  "+item.name:item.first+" × "+item.name,12,false));
        }
    }

    /** How far the zoomed map may be moved: never so far that an edge of it leaves its own fitted place. */
    static float clampPan(float pan,float fitted,float zoom){
        float limit=Math.max(0f,(fitted*zoom-fitted)/2f);
        return Math.max(-limit,Math.min(limit,pan));
    }
    /** The zone map: the game's own picture, the markers the game's map shows, and the hero. */
    private final class MapView extends View {
        private final Paint paint=new Paint(Paint.ANTI_ALIAS_FLAG|Paint.FILTER_BITMAP_FLAG);
        private final RectF where=new RectF();private final Path arrow=new Path();
        // 14.0.14 (owner on the Thor, 2026-12-17: "I would like to be able to pinch and zoom in/out on the map on
        // the second screen"): two fingers zoom about the point between them, one finger drags, a double tap
        // goes back to the whole map. The zoom is the view's own; a new zone's map starts whole again.
        static final float MAX_ZOOM=8f;
        private float zoom=1f,panX,panY;private String zoomedKey;
        private final ScaleGestureDetector pinch;private final GestureDetector drag;
        MapView(Context context){
            super(context);
            pinch=new ScaleGestureDetector(context,new ScaleGestureDetector.SimpleOnScaleGestureListener(){
                @Override public boolean onScale(ScaleGestureDetector detector){
                    float before=zoom,after=Math.max(1f,Math.min(MAX_ZOOM,zoom*detector.getScaleFactor()));
                    if(after==before)return true;
                    // The map point under the fingers stays under them: its offset from the view's centre grows with the zoom.
                    float fx=detector.getFocusX()-getWidth()/2f,fy=detector.getFocusY()-getHeight()/2f,ratio=after/before;
                    panX=fx-(fx-panX)*ratio;panY=fy-(fy-panY)*ratio;zoom=after;
                    invalidate();return true;
                }
            });
            drag=new GestureDetector(context,new GestureDetector.SimpleOnGestureListener(){
                @Override public boolean onDown(MotionEvent event){return true;}
                @Override public boolean onScroll(MotionEvent first,MotionEvent now,float dx,float dy){
                    if(zoom<=1f||pinch.isInProgress())return false;
                    panX-=dx;panY-=dy;invalidate();return true;
                }
                @Override public boolean onDoubleTap(MotionEvent event){zoom=1f;panX=panY=0f;invalidate();return true;}
            });
        }
        @Override public boolean onTouchEvent(MotionEvent event){
            // The list around the panel must not take a drag that belongs to the map.
            if(getParent()!=null)getParent().requestDisallowInterceptTouchEvent(zoom>1f||event.getPointerCount()>1);
            boolean scaled=pinch.onTouchEvent(event),dragged=drag.onTouchEvent(event);
            return scaled||dragged||super.onTouchEvent(event);
        }
        private int colour(int type){
            switch(type){
                case CpCompanionState.MARK_MISSION:case CpCompanionState.MARK_WAYPOINT:return 0xffff5a36;
                case CpCompanionState.MARK_THUMBTACK:return 0xffff4fd8;
                case CpCompanionState.MARK_CONTACT:return 0xff5ad1ff;
                case CpCompanionState.MARK_TRAIN:return 0xffffd83a;
                case CpCompanionState.MARK_HOSPITAL:return 0xff7dff7a;
                case CpCompanionState.MARK_STORE:case CpCompanionState.MARK_TRAINER:return 0xffffffff;
                default:return 0xffb9c7d3;
            }
        }
        @Override protected void onDraw(Canvas canvas){
            float density=getResources().getDisplayMetrics().density;
            int w=getWidth(),h=getHeight();
            if(w<=0||h<=0)return;
            CpCompanionState s=state;
            paint.setStyle(Paint.Style.FILL);paint.setTypeface(ClientActivity.cohFace(true));paint.setTextSize(13*density);
            if(!s.hasBounds||!s.inGame){
                paint.setColor(TEXT);
                canvas.drawText(s.inGame?"No map for this place yet.":"The map appears when a hero is in a zone.",12*density,28*density,paint);
                return;
            }
            // The picture's shape when there is one, else the zone's own proportions; fitted and centred.
            float mapW=mapBitmap!=null?mapBitmap.getWidth():Math.max(1,s.maxX-s.minX),mapH=mapBitmap!=null?mapBitmap.getHeight():Math.max(1,s.maxZ-s.minZ);
            String key=s.mapPicture==null?"":s.mapPicture;
            if(!key.equals(zoomedKey)){zoomedKey=key;zoom=1f;panX=panY=0f;}     // another zone: the whole map again
            float fit=Math.min(w/mapW,h/mapH),scale=fit*zoom,drawW=mapW*scale,drawH=mapH*scale;
            panX=clampPan(panX,mapW*fit,zoom);panY=clampPan(panY,mapH*fit,zoom);
            float left=(w-drawW)/2f+panX,top=(h-drawH)/2f+panY;
            canvas.save();canvas.clipRect((w-mapW*fit)/2f,(h-mapH*fit)/2f,(w+mapW*fit)/2f,(h+mapH*fit)/2f);
            where.set(left,top,left+drawW,top+drawH);
            if(mapBitmap!=null){paint.setColor(Color.WHITE);canvas.drawBitmap(mapBitmap,null,where,paint);}
            else{
                paint.setColor(0xff0b2a55);canvas.drawRect(where,paint);
                paint.setColor(TEXT);canvas.drawText("No map picture for this place (a mission or a base has none).",left+8*density,top+22*density,paint);
            }
            paint.setTextSize(10*density);
            for(CpCompanionState.Mark mark:s.marks()){
                float[] at=s.onMap(mark.x,mark.z);
                if(at==null||at[0]<0||at[0]>1||at[1]<0||at[1]>1)continue;
                float x=left+at[0]*drawW,y=top+at[1]*drawH;
                boolean big=mark.type==CpCompanionState.MARK_MISSION||mark.type==CpCompanionState.MARK_WAYPOINT||mark.type==CpCompanionState.MARK_THUMBTACK;
                if(mark.type!=CpCompanionState.MARK_NEIGHBORHOOD){
                    paint.setColor(INK);canvas.drawCircle(x,y,(big?7:4.5f)*density,paint);
                    paint.setColor(colour(mark.type));canvas.drawCircle(x,y,(big?5.5f:3.2f)*density,paint);
                }
                if(big||mark.type==CpCompanionState.MARK_NEIGHBORHOOD||mark.type==CpCompanionState.MARK_TRAIN||mark.type==CpCompanionState.MARK_HOSPITAL){
                    if(mark.name.isEmpty())continue;
                    float tx=x+7*density,ty=y+4*density;
                    paint.setColor(INK);canvas.drawText(mark.name,tx+density,ty+density,paint);
                    paint.setColor(mark.type==CpCompanionState.MARK_NEIGHBORHOOD?TEXT:colour(mark.type));canvas.drawText(mark.name,tx,ty,paint);
                }
            }
            if(s.hasPosition){
                float[] at=s.onMap(s.x,s.z);
                if(at!=null){
                    float x=left+Math.max(0f,Math.min(1f,at[0]))*drawW,y=top+Math.max(0f,Math.min(1f,at[1]))*drawH,r=9*density;
                    canvas.save();canvas.rotate(s.headingOnMap(),x,y);
                    arrow.rewind();arrow.moveTo(x,y-r*1.4f);arrow.lineTo(x+r*0.9f,y+r);arrow.lineTo(x,y+r*0.45f);arrow.lineTo(x-r*0.9f,y+r);arrow.close();
                    paint.setColor(INK);paint.setStyle(Paint.Style.STROKE);paint.setStrokeWidth(3*density);canvas.drawPath(arrow,paint);
                    paint.setStyle(Paint.Style.FILL);paint.setColor(YELLOW);canvas.drawPath(arrow,paint);
                    canvas.restore();
                }
            }
            canvas.restore();
            if(zoom>1f){
                paint.setStyle(Paint.Style.FILL);paint.setTextSize(11*density);
                String label=String.format(java.util.Locale.ROOT,"%.1fx  (double tap: whole map)",zoom);
                paint.setColor(INK);canvas.drawText(label,9*density,h-9*density,paint);
                paint.setColor(TEXT);canvas.drawText(label,8*density,h-10*density,paint);
            }
        }
    }
}
