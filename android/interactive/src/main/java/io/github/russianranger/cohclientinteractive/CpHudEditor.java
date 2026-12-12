package io.github.russianranger.cohclientinteractive;

import android.app.Activity;
import android.app.AlertDialog;
import android.graphics.Color;
import android.text.InputFilter;
import android.view.Gravity;
import android.widget.Button;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.HorizontalScrollView;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;
import java.io.IOException;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

/**
 * ConsolePort controller layer, 14.0.1: arranging the button HUD on the game itself (owner,
 * 2026-12-07: "I want to be able to adjust what is in each block - whether that is drag and drop
 * or a menu to designate power slot 1 or power slot 2 on action bar 1/2/3 ... preferably both
 * similar to how console port does it"; "repositioned ... villain red ... heroes blue ... an
 * opacity").
 *
 * The HUD view does the touching (CpHudView's arrange mode): a tap on a block names what it does and a
 * second tap asks for this class's menu (14.0.5); drags exchange two blocks, put one of the hero's powers on a block, or move the
 * HUD. This class owns the bar across the top (which trigger set is shown, size, opacity,
 * colours, the place back to the middle, Cancel, Save) and the menus: a tray slot (first,
 * second or third tray, slot 1 to 10), one of this hero's powers (the game lists them, client
 * patch 0142), any other action, a ring, a power or an inspiration by name, or nothing.
 * Rings' slices and the other settings stay in CpBindingsDialog. Nothing is saved until Save.
 */
final class CpHudEditor implements CpHudView.EditListener {
    interface Host {
        /** alsoDefault: with a hero in the world, also as the default layout (heroes without their own use it). */
        void save(CpScheme next,boolean alsoDefault) throws IOException;
        /** 14.0.5: the hero in the world a Save is for (0: none, the default layout is saved), and its name. */
        int hero();
        String heroName();
        /** That hero has a layout of its own (else it is using the default one). */
        boolean ownLayout();
        /** The other layouts this one can be copied from, and one of them. */
        List<CpHeroSchemes.Entry> copies();
        CpScheme copy(int hero);
        /** The editor is gone (saved or not): the HUD shows the saved scheme again. */
        void closed();
        /** The game's state as last read (the hero's powers for the menu). */
        CpHudState state();
    }
    static final float SCALE_STEP=.05f,OPACITY_STEP=.1f;
    private static final String[] THEME_LABELS={"Colours: follow the game","Colours: hero blue","Colours: villain red"};
    private final Activity activity;
    private final FrameLayout root;
    private final CpHudView hud;
    private final Host host;
    private CpScheme.Draft draft;
    private HorizontalScrollView bar;
    private Button setButton,themeButton,listButton,ringButton;
    private TextView keys;
    private boolean open;

    CpHudEditor(Activity activity,FrameLayout root,CpHudView hud,Host host){this.activity=activity;this.root=root;this.hud=hud;this.host=host;}
    boolean isOpen(){return open;}

    void open(CpScheme current){
        if(open)return;
        open=true;draft=new CpScheme.Draft(current);
        hud.beginEdit(draft,this);hud.setAlpha(draft.opacity);
        LinearLayout row=new LinearLayout(activity);row.setOrientation(LinearLayout.HORIZONTAL);row.setGravity(Gravity.CENTER_VERTICAL);
        row.setPadding(12,6,12,6);row.setBackgroundColor(0xe60a0d14);
        setButton=add(row,"",()->{hud.setEditSet((hud.editSet()+1)%CpScheme.SETS.size());labels();});
        add(row,"Size −",()->scale(-SCALE_STEP));add(row,"Size +",()->scale(SCALE_STEP));
        add(row,"Fainter",()->opacity(-OPACITY_STEP));add(row,"Stronger",()->opacity(OPACITY_STEP));
        themeButton=add(row,"",()->{draft.theme=CpScheme.THEMES.get((CpScheme.THEMES.indexOf(draft.theme)+1)%CpScheme.THEMES.size());hud.rebuildEdit();labels();});
        add(row,"HUD to the middle",()->{draft.place(0,0);hud.rebuildEdit();});
        // 14.0.4: the row of powers shows one power set at a time; this jumps to one.
        add(row,"Power set…",this::choosePowerSet);
        // 14.0.6: the list shows the hero's powers or the actions, as bubbles to drag; a ring can be arranged in place of the buttons.
        listButton=add(row,"",()->{hud.showActions(!hud.showsActions());labels();});
        ringButton=add(row,"",this::chooseRing);
        // 14.0.5: each hero has its own layout; another hero's (or the default one) can be taken as a start.
        add(row,"Copy from…",this::copyFrom);
        keys=new TextView(activity);keys.setTextColor(Color.rgb(201,209,220));keys.setTextSize(12);keys.setPadding(16,0,16,0);row.addView(keys);
        add(row,"Cancel",this::close);
        add(row,"Save",this::save);
        bar=new HorizontalScrollView(activity);bar.addView(row);
        root.addView(bar,new FrameLayout.LayoutParams(FrameLayout.LayoutParams.WRAP_CONTENT,FrameLayout.LayoutParams.WRAP_CONTENT,Gravity.TOP|Gravity.CENTER_HORIZONTAL));
        labels();refreshKeys();
    }
    private Button add(LinearLayout row,String label,Runnable action){
        Button button=new Button(activity);button.setText(label);button.setAllCaps(false);button.setTextSize(13);
        button.setOnClickListener(view->action.run());row.addView(button);return button;
    }
    private void labels(){
        int set=hud.editSet();
        setButton.setText("Showing: "+(set==0?"no trigger":"hold "+CpScheme.setLabel(set))+" (tap to change)");
        themeButton.setText(THEME_LABELS[Math.max(0,CpScheme.THEMES.indexOf(draft.theme))]);
        listButton.setText(hud.showsActions()?"List: actions (tap for powers)":"List: powers (tap for actions)");
        ringButton.setText(hud.editRing()==null?"Arranging: buttons (tap for a ring)":"Arranging: "+CpAction.RING_NAMES.get(hud.editRing())+" ring");
    }
    /** 14.0.6: arrange the buttons or one of the rings; in a ring, drop what this hero does not have. */
    private void chooseRing(){
        final List<String> items=new ArrayList<>();final List<String> rings=new ArrayList<>();
        items.add("The buttons");rings.add(null);
        for(String ring:CpAction.RINGS){items.add("The "+CpAction.RING_NAMES.get(ring)+" ring");rings.add(ring);}
        final String now=hud.editRing();
        if(now!=null)items.add("Empty the slices with powers this hero does not have ("+CpAction.RING_NAMES.get(now)+" ring)");
        new AlertDialog.Builder(activity).setTitle("Arrange").setItems(items.toArray(new String[0]),(dialog,which)->{
            if(!open)return;
            if(which<rings.size()){hud.setEditRing(rings.get(which));labels();return;}
            CpHudState game=host.state();
            if(game.powers().isEmpty()){Toast.makeText(activity,"The game lists a hero's powers once that hero is in the world.",Toast.LENGTH_LONG).show();return;}
            List<String> names=new ArrayList<>();for(String[] power:game.powers())names.add(power[0]);
            int emptied=draft.keepPowers(now,names);
            hud.rebuildEdit();refreshKeys();
            Toast.makeText(activity,emptied==0?"Every power in this ring is one this hero has.":emptied+(emptied==1?" slice":" slices")+" emptied. Save keeps it.",Toast.LENGTH_SHORT).show();
        }).setNegativeButton("Cancel",null).show();
    }
    @Override public void sliceTapped(final String ring,final int index){
        if(!open)return;
        final String target="@"+ring+"#"+index;
        CpAction now=CpAction.find(draft.rings.get(ring).get(index));
        final String[] items={"A power of this hero…","Another action…","A power by name…","An inspiration by name…","Nothing"};
        new AlertDialog.Builder(activity).setTitle(where(target,0)+": "+(now==null?"empty":now.label)).setItems(items,(dialog,which)->{
            switch(which){
                case 0:powerOfHero(target,0);break;
                case 1:pick(target,0,"Another action",ids(1));break;
                case 2:askName(target,0,"power","Power name, as the game shows it (for example Fire Blast)");break;
                case 3:askName(target,0,"insp","Inspiration name, as the game shows it (for example Respite)");break;
                default:assign(target,0,null);
            }
        }).setNegativeButton("Cancel",null).show();
    }
    private void scale(float step){
        draft.scale=Math.round(Math.max(CpScheme.MIN_SCALE,Math.min(CpScheme.MAX_SCALE,draft.scale+step))*100)/100f;hud.rebuildEdit();
    }
    private void opacity(float step){
        draft.opacity=Math.round(Math.max(CpScheme.MIN_OPACITY,Math.min(CpScheme.MAX_OPACITY,draft.opacity+step))*100)/100f;
        hud.setAlpha(draft.opacity);hud.rebuildEdit();
    }
    private void refreshKeys(){
        try{
            CpBindFile.Result result=CpBindFile.generate(draft.build());
            keys.setText(result.unassigned.isEmpty()?"Spare keys: "+result.chords.size()+" of "+CpBindFile.POOL.size()
                    :result.unassigned.size()+" commands have no spare key: remove some");
        }catch(RuntimeException refused){keys.setText(String.valueOf(refused.getMessage()));}
    }
    void close(){
        if(!open)return;
        open=false;hud.endEdit();
        if(bar!=null){root.removeView(bar);bar=null;}
        host.closed();
    }
    private void save(){
        // 14.0.5: with a hero in the world the layout is that hero's; it can also become the default one.
        if(host.hero()<=0){save(false);return;}
        String name=host.heroName();
        new AlertDialog.Builder(activity).setTitle("Save this controller layout")
            .setItems(new String[]{"For "+name+" only","For "+name+", and as the default for heroes without their own layout"},(dialog,which)->save(which==1))
            .setNegativeButton("Cancel",null).show();
    }
    private void save(boolean alsoDefault){
        try{
            CpScheme next=draft.build();
            CpBindFile.Result binds=CpBindFile.generate(next);
            host.save(next,alsoDefault);
            if(!binds.unassigned.isEmpty())Toast.makeText(activity,binds.unassigned.size()+" commands have no spare key and will not work: remove some bindings",Toast.LENGTH_LONG).show();
            close();
        }catch(IOException|RuntimeException failure){Toast.makeText(activity,String.valueOf(failure.getMessage()),Toast.LENGTH_LONG).show();}
    }
    /** Another layout as the start of this one: nothing is saved until Save. */
    private void copyFrom(){
        final List<CpHeroSchemes.Entry> entries=host.copies();
        if(entries.isEmpty()){Toast.makeText(activity,"There is no other saved layout yet. A hero gets its own when you save with that hero in the world.",Toast.LENGTH_LONG).show();return;}
        String[] names=new String[entries.size()];
        for(int i=0;i<names.length;i++)names[i]=entries.get(i).hero==0?entries.get(i).label:entries.get(i).label+"'s layout";
        String title=host.hero()>0?host.heroName()+(host.ownLayout()?" has its own layout":" is using the default layout")+" · copy from":"Copy from";
        new AlertDialog.Builder(activity).setTitle(title).setItems(names,(dialog,which)->{
            if(!open)return;
            try{
                CpScheme.Draft copy=new CpScheme.Draft(host.copy(entries.get(which).hero));
                // The draft object is the one the HUD edits: its contents are replaced.
                draft.buttons.clear();draft.buttons.putAll(copy.buttons);draft.rings.clear();draft.rings.putAll(copy.rings);
                draft.hud=copy.hud;draft.swap=copy.swap;draft.petals=copy.petals;draft.hold=copy.hold;draft.pointerWake=copy.pointerWake;
                draft.scale=copy.scale;draft.opacity=copy.opacity;draft.look=copy.look;draft.lookSpeed=copy.lookSpeed;draft.x=copy.x;draft.y=copy.y;draft.theme=copy.theme;
                hud.setAlpha(draft.opacity);hud.rebuildEdit();labels();refreshKeys();
                Toast.makeText(activity,"Copied. Save keeps it.",Toast.LENGTH_SHORT).show();
            }catch(RuntimeException failure){Toast.makeText(activity,String.valueOf(failure.getMessage()),Toast.LENGTH_LONG).show();}
        }).setNegativeButton("Cancel",null).show();
    }

    // ---- CpHudView.EditListener ----------------------------------------------------------------
    @Override public void draftChanged(){refreshKeys();}
    @Override public void blockTapped(final String button,final int set){
        if(!open)return;
        CpAction now=CpAction.find(draft.buttons.get(button).get(set));
        String title=where(button,set)+": "+(now==null?"nothing":now.label);
        final String[] items={"A tray slot…","A power of this hero…","Another action…","A ring…","A power by name…","An inspiration by name…","Nothing"};
        new AlertDialog.Builder(activity).setTitle(title).setItems(items,(dialog,which)->{
            switch(which){
                case 0:pick(button,set,"A tray slot",ids(0));break;
                case 1:powerOfHero(button,set);break;
                case 2:pick(button,set,"Another action",ids(1));break;
                case 3:pick(button,set,"A ring",ids(2));break;
                case 4:askName(button,set,"power","Power name, as the game shows it (for example Fire Blast)");break;
                case 5:askName(button,set,"insp","Inspiration name, as the game shows it (for example Respite)");break;
                default:assign(button,set,null);
            }
        }).setNegativeButton("Cancel",null).show();
    }
    /** 14.0.4: by power set when the game names the sets (client patch 0148) and there is more than one. */
    private void powerOfHero(final String button,final int set){
        final CpHudState game=host.state();
        final List<String> sets=game.powerSets();
        if(game.powers().isEmpty())Toast.makeText(activity,"The game lists a hero's powers once that hero is in the world. Until then, use \"A power by name\".",Toast.LENGTH_LONG).show();
        else if(sets.size()<2)pickPower(button,set,"A power of this hero",game.powers());
        else{
            String[] names=new String[sets.size()];
            for(int i=0;i<names.length;i++)names[i]=(sets.get(i).isEmpty()?"Other powers":sets.get(i))+" ("+game.powersOf(sets.get(i)).size()+")";
            new AlertDialog.Builder(activity).setTitle("A power of this hero: which set?").setItems(names,(d,index)->
                pickPower(button,set,sets.get(index).isEmpty()?"Other powers":sets.get(index),game.powersOf(sets.get(index)))).setNegativeButton("Cancel",null).show();
        }
    }
    private void choosePowerSet(){
        final CpHudState game=host.state();
        final List<String> sets=game.powerSets();
        if(sets.isEmpty()){Toast.makeText(activity,"The game lists a hero's powers once that hero is in the world.",Toast.LENGTH_LONG).show();return;}
        String[] names=new String[sets.size()];
        for(int i=0;i<names.length;i++)names[i]=(sets.get(i).isEmpty()?"Other powers":sets.get(i))+" ("+game.powersOf(sets.get(i)).size()+")";
        new AlertDialog.Builder(activity).setTitle("Show the powers of which set?").setItems(names,(d,index)->hud.showPowerSet(sets.get(index)))
            .setNegativeButton("Cancel",null).show();
    }
    private void pickPower(String button,int set,String title,List<String[]> powers){
        List<String> ids=new ArrayList<>();
        for(String[] power:powers)if(CpAction.nameProblem(power[0])==null)ids.add("power:"+power[0]);
        if(ids.isEmpty())Toast.makeText(activity,"None of these powers has a name a bind can carry; use \"A power by name\".",Toast.LENGTH_LONG).show();
        else pick(button,set,title,ids);
    }
    /** A button with its trigger set, or (14.0.6) a slice of a ring, written "@ring#index". */
    private static String where(String button,int set){
        if(button.startsWith("@")){int hash=button.indexOf('#');return CpAction.RING_NAMES.get(button.substring(1,hash))+" ring · slice "+(Integer.parseInt(button.substring(hash+1))+1);}
        return (set==0?"":CpScheme.setLabel(set)+" + ")+CpInput.buttonLabel(button);
    }
    /** kind 0: the thirty tray slots; 1: every other action that is not a ring; 2: the rings. */
    private static List<String> ids(int kind){
        List<String> ids=new ArrayList<>();
        for(CpAction action:CpAction.catalog()){
            boolean tray=action.trayKind()>=0,ring=action.kind==CpAction.Kind.RING;
            if(kind==0?tray:kind==2?ring:!tray&&!ring)ids.add(action.id);
        }
        return ids;
    }
    private void pick(final String button,final int set,String title,final List<String> ids){
        String[] labels=new String[ids.size()];
        for(int i=0;i<labels.length;i++){
            CpAction action=CpAction.find(ids.get(i));
            labels[i]=action==null?ids.get(i):action.trayKind()>=0||action.kind==CpAction.Kind.RING||action.powerName()!=null?action.label
                    :action.group+" · "+action.label+(action.needs.isEmpty()?"":" (needs "+action.needs+")");
        }
        new AlertDialog.Builder(activity).setTitle(where(button,set)+" · "+title.toLowerCase(Locale.ROOT)).setItems(labels,(dialog,which)->assign(button,set,ids.get(which)))
                .setNegativeButton("Cancel",null).show();
    }
    private void askName(final String button,final int set,final String family,String hint){
        final EditText field=new EditText(activity);field.setSingleLine(true);
        field.setFilters(new InputFilter[]{new InputFilter.LengthFilter(CpAction.NAME_MAX)});field.setHint(hint);
        new AlertDialog.Builder(activity).setTitle(where(button,set)).setView(field).setNegativeButton("Cancel",null).setPositiveButton("Use",(dialog,which)->{
            String name=field.getText().toString().trim(),problem=CpAction.nameProblem(name);
            if(problem!=null){Toast.makeText(activity,problem,Toast.LENGTH_LONG).show();return;}
            assign(button,set,family+":"+name);
        }).show();
    }
    private void assign(String button,int set,String id){
        if(!open||id!=null&&!CpAction.valid(id))return;
        if(button.startsWith("@")){int hash=button.indexOf('#');draft.rings.get(button.substring(1,hash)).set(Integer.parseInt(button.substring(hash+1)),id);}
        else draft.buttons.get(button).set(set,id);
        hud.rebuildEdit();refreshKeys();
    }
}
