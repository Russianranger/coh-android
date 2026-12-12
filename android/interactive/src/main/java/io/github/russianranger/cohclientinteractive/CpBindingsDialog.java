package io.github.russianranger.cohclientinteractive;

import android.app.Activity;
import android.app.AlertDialog;
import android.text.InputFilter;
import android.text.InputType;
import android.view.View;
import android.widget.*;
import java.io.IOException;
import java.util.*;

/**
 * ConsolePort controller layer: edits consoleport.json without closing the game, in the style of
 * ControllerDialog (touch, or the D-pad's ordinary focus while capture is off). Buttons: four
 * actions each (no trigger, LT, RT, LT+RT). Rings: eight slices each. Settings: the HUD and its
 * size and opacity, swapping icons, the small icons, ring style, pointer wake, and mouse look
 * (start mode, turning speed). Save
 * validates, writes the file and the bind file, and loads the binds into the game again.
 */
final class CpBindingsDialog {
    interface Saver {void save(CpScheme next)throws IOException;}
    private static final String[] SLICE_NAMES={"Top","Top right","Right","Bottom right","Bottom","Bottom left","Left","Top left"};
    private final Activity activity;
    private final CpScheme current;
    private final Saver saver;
    private final Runnable dismissed;
    private CpScheme.Draft draft;
    private final List<String> named=new ArrayList<>();
    private LinearLayout root,rows,ringRows;
    private Spinner buttonPicker,ringPicker;
    private EditText scale,opacity,lookSpeed;
    private TextView keys;
    private String editingButton=CpScheme.BUTTONS.get(0),editingRing=CpAction.RINGS.get(0);

    CpBindingsDialog(Activity activity,CpScheme current,Saver saver,Runnable dismissed){this.activity=activity;this.current=current;this.saver=saver;this.dismissed=dismissed;}

    private TextView label(LinearLayout parent,String value){TextView v=new TextView(activity);v.setText(value);v.setPadding(8,12,8,4);parent.addView(v);return v;}
    /** A setting's checkbox; "Defaults" sets it again from the draft. */
    private void check(String value,final Flag flag){
        final CheckBox box=new CheckBox(activity);box.setText(value);box.setChecked(flag.get());
        box.setOnCheckedChangeListener((v,on)->flag.set(on));root.addView(box);
        resync.add(()->box.setChecked(flag.get()));
    }
    interface Flag {boolean get();void set(boolean on);}
    private final List<Runnable> resync=new ArrayList<>();
    private void button(String value,Runnable action){Button b=new Button(activity);b.setText(value);b.setAllCaps(false);b.setOnClickListener(v->action.run());root.addView(b);}
    private EditText number(String value){EditText e=new EditText(activity);e.setInputType(InputType.TYPE_CLASS_NUMBER|InputType.TYPE_NUMBER_FLAG_DECIMAL);e.setText(value);root.addView(e);return e;}
    private Spinner spinner(LinearLayout parent,List<String> labels,int selected,final IntConsumer picked){
        Spinner s=new Spinner(activity);
        s.setAdapter(new ArrayAdapter<>(activity,android.R.layout.simple_spinner_dropdown_item,labels));
        s.setSelection(Math.max(0,selected));parent.addView(s);
        s.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener(){
            @Override public void onItemSelected(AdapterView<?> p,View v,int pos,long id){picked.accept(pos);}
            @Override public void onNothingSelected(AdapterView<?> p){}
        });
        return s;
    }
    interface IntConsumer {void accept(int value);}

    void show(){
        draft=new CpScheme.Draft(current);
        collectNamed();
        root=new LinearLayout(activity);root.setOrientation(LinearLayout.VERTICAL);root.setPadding(20,8,20,12);
        label(root,"Hold LT, RT or both to switch every button to another set; the HUD shows what each button does. "
                +"Game commands reach the game through spare keys the app binds for you: the bind file loads when your hero enters the game, and again after Save. "
                +"Start always opens the options menu. The left stick walks. The right stick turns the camera (mouse look: the cursor is hidden) or moves the cursor (free cursor); "
                +"the action \"Right stick: mouse look / free cursor\" switches between the two, on R3 unless you move it. A touch on the game, or a dialog of the game, also brings the cursor.");
        check("Show the button HUD",new Flag(){public boolean get(){return draft.hud;}public void set(boolean on){draft.hud=on;}});
        check("Big icons switch to the held set (off: the small icons light up)",new Flag(){public boolean get(){return draft.swap;}public void set(boolean on){draft.swap=on;}});
        check("Show the small LT, RT and LT + RT icons",new Flag(){public boolean get(){return draft.petals;}public void set(boolean on){draft.petals=on;}});
        check("Rings: press, point with the right stick, release (off: a tap opens, A uses, B closes)",new Flag(){public boolean get(){return draft.hold;}public void set(boolean on){draft.hold=on;}});
        check("The right stick wakes the cursor for 4 seconds: A clicks, B closes (also while the game shows a dialog)",new Flag(){public boolean get(){return draft.pointerWake;}public void set(boolean on){draft.pointerWake=on;}});
        check("The right stick starts in mouse look when a hero enters the world (off: it starts as the free cursor)",new Flag(){public boolean get(){return draft.look;}public void set(boolean on){draft.look=on;}});
        label(root,"Mouse look: fastest turn, in degrees a second ("+CpScheme.MIN_LOOK_SPEED+"–"+CpScheme.MAX_LOOK_SPEED+")");lookSpeed=number(Integer.toString(draft.lookSpeed));
        label(root,"HUD size (0.6–1.4)");scale=number(Float.toString(draft.scale));
        label(root,"HUD opacity (0.3–1.0)");opacity=number(Float.toString(draft.opacity));
        label(root,"Button");
        List<String> buttonLabels=new ArrayList<>();for(String b:CpScheme.BUTTONS)buttonLabels.add(CpInput.buttonLabel(b));
        buttonPicker=spinner(root,buttonLabels,0,pos->{editingButton=CpScheme.BUTTONS.get(pos);renderButton();});
        rows=new LinearLayout(activity);rows.setOrientation(LinearLayout.VERTICAL);root.addView(rows);
        button("Add a power by name…",()->askName("power","Power name, as the game shows it (for example Fire Blast)"));
        button("Add an inspiration by name…",()->askName("insp","Inspiration name, as the game shows it (for example Dramatic Improvement)"));
        label(root,"Ring");
        List<String> ringLabels=new ArrayList<>();for(String r:CpAction.RINGS)ringLabels.add(CpAction.RING_NAMES.get(r));
        ringPicker=spinner(root,ringLabels,0,pos->{editingRing=CpAction.RINGS.get(pos);renderRing();});
        ringRows=new LinearLayout(activity);ringRows.setOrientation(LinearLayout.VERTICAL);root.addView(ringRows);
        keys=label(root,"");
        renderButton();renderRing();
        ScrollView scroll=new ScrollView(activity);scroll.addView(root);
        AlertDialog dialog=new AlertDialog.Builder(activity).setTitle("ConsolePort bindings").setView(scroll)
                .setPositiveButton("Save",null).setNegativeButton("Cancel",null).setNeutralButton("Defaults",null).create();
        dialog.setOnDismissListener(d->dismissed.run());dialog.show();
        dialog.getButton(AlertDialog.BUTTON_NEUTRAL).setOnClickListener(v->{
            CpScheme defaults=CpScheme.defaults();draft=new CpScheme.Draft(defaults);collectNamed();
            scale.setText(Float.toString(draft.scale));opacity.setText(Float.toString(draft.opacity));lookSpeed.setText(Integer.toString(draft.lookSpeed));renderButton();renderRing();
            for(Runnable r:resync)r.run();
            Toast.makeText(activity,"Defaults in the editor; Save keeps them",Toast.LENGTH_SHORT).show();
        });
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v->{
            try{
                draft.scale=Float.parseFloat(scale.getText().toString().trim());draft.opacity=Float.parseFloat(opacity.getText().toString().trim());
                draft.lookSpeed=Math.round(Float.parseFloat(lookSpeed.getText().toString().trim()));
                CpScheme next=draft.build();
                CpBindFile.Result binds=CpBindFile.generate(next);
                saver.save(next);
                if(!binds.unassigned.isEmpty())Toast.makeText(activity,binds.unassigned.size()+" commands have no spare key and will not work: remove some bindings",Toast.LENGTH_LONG).show();
                dialog.dismiss();
            }catch(NumberFormatException e){Toast.makeText(activity,"Enter numbers for the turning speed, the HUD size and the opacity",Toast.LENGTH_LONG).show();}
            catch(IOException|RuntimeException e){Toast.makeText(activity,String.valueOf(e.getMessage()),Toast.LENGTH_LONG).show();}
        });
    }
    /** Powers and inspirations by name already in the scheme stay offered. */
    private void collectNamed(){
        named.clear();
        List<List<String>> all=new ArrayList<>(draft.buttons.values());all.addAll(draft.rings.values());
        for(List<String> list:all)for(String id:list)if(id!=null&&(id.startsWith("power:")||id.startsWith("insp:"))&&!named.contains(id)&&!builtIn(id))named.add(id);
    }
    private static boolean builtIn(String id){for(CpAction a:CpAction.catalog())if(a.id.equals(id))return true;return false;}
    /** "Nothing", the catalog and the names added; rings only for buttons (a ring cannot open a ring). */
    private List<String> choices(boolean includeRings){
        List<String> ids=new ArrayList<>();ids.add(null);
        for(CpAction a:CpAction.catalog())if(includeRings||a.kind!=CpAction.Kind.RING)ids.add(a.id);
        ids.addAll(named);
        return ids;
    }
    private static List<String> labels(List<String> ids){
        List<String> out=new ArrayList<>();
        for(String id:ids){CpAction a=CpAction.find(id);out.add(a==null?"Nothing":a.group+" · "+a.label+(a.needs.isEmpty()?"":" (needs "+a.needs+")"));}
        return out;
    }
    private void renderButton(){
        if(rows==null)return;
        rows.removeAllViews();
        final List<String> ids=choices(true);List<String> names=labels(ids);
        final List<String> actions=draft.buttons.get(editingButton);
        for(int set=0;set<CpScheme.SETS.size();set++){
            final int index=set;
            label(rows,(set==0?"No trigger":"Hold "+CpScheme.setLabel(set))+" + "+CpInput.buttonLabel(editingButton));
            spinner(rows,names,ids.indexOf(actions.get(set)),pos->{actions.set(index,ids.get(pos));refreshKeys();});
        }
        refreshKeys();
    }
    private void renderRing(){
        if(ringRows==null)return;
        ringRows.removeAllViews();
        final List<String> ids=choices(false);
        List<String> names=labels(ids);
        final List<String> slices=draft.rings.get(editingRing);
        for(int i=0;i<CpScheme.RING_SIZE;i++){
            final int index=i;
            label(ringRows,SLICE_NAMES[i]);
            spinner(ringRows,names,ids.indexOf(slices.get(i)),pos->{slices.set(index,ids.get(pos));refreshKeys();});
        }
        refreshKeys();
    }
    private void refreshKeys(){
        if(keys==null)return;
        try{
            CpBindFile.Result r=CpBindFile.generate(draft.build());
            int used=r.chords.size();
            keys.setText(r.unassigned.isEmpty()?"Spare keys: "+used+" of "+CpBindFile.POOL.size()+" in use."
                    :"Too many different commands: "+r.unassigned.size()+" have no spare key ("+CpBindFile.POOL.size()+" available). Remove some bindings.");
        }catch(RuntimeException e){keys.setText(String.valueOf(e.getMessage()));}
    }
    private void askName(final String family,String hint){
        final EditText field=new EditText(activity);field.setSingleLine(true);
        field.setFilters(new InputFilter[]{new InputFilter.LengthFilter(CpAction.NAME_MAX)});field.setHint(hint);
        new AlertDialog.Builder(activity).setTitle(family.equals("power")?"Add a power":"Add an inspiration").setView(field)
                .setNegativeButton("Cancel",null).setPositiveButton("Add",(d,w)->{
                    String name=field.getText().toString().trim(),problem=CpAction.nameProblem(name);
                    if(problem!=null){Toast.makeText(activity,problem,Toast.LENGTH_LONG).show();return;}
                    String id=family+":"+name;
                    if(!named.contains(id)&&!builtIn(id))named.add(id);
                    renderButton();renderRing();
                    Toast.makeText(activity,name+" can now be chosen in the lists",Toast.LENGTH_SHORT).show();
                }).show();
    }
}
