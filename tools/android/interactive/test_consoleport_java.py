"""ConsolePort controller layer (docs/consoleport_controller_handoff.md; staged in PR 13, installed and
reviewed for 0.13.99).

Runs the shipped Cp* classes on a desktop JDK: the action catalog, consoleport.json, the bind
file, the button state machine (sets, chords, rings, pointer wake) through the real
ControllerBridge, the game's HUD state, the icon paths, and a HUD draw in every state. Android
views compile against the stand-ins below (signatures as in the SDK; they draw nothing). Also
checks the wiring: the activity, the controller manager, the launch option, the keyboard dialog,
the /bind_load allow lists, the guest's bind link and HUD file, the client patches and the build.

Owner, 2026-12-02: "make the controller input more streamlined, similar to Consoleport for World
of Warcraft" and, after the mockup, "put this into a handoff document and all the necessary code".
"""
from pathlib import Path
import os
import re
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[3]
JAVA = ROOT / 'android/interactive/src/main/java/io/github/russianranger/cohclientinteractive'
MOCKUP = ROOT / 'integrations/consoleport/reference/consoleport_hud_mockup.dc.html'
PACKAGE = 'io.github.russianranger.cohclientinteractive'
CP_SOURCES = ('CpAction', 'CpBindFile', 'CpBindingsDialog', 'CpController', 'CpHudState', 'CpHudView', 'CpIcons',
              'CpInput', 'CpScheme', 'CpSvgPath')
sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(ROOT / 'tools/android/interactive'))
from test_storage_ui import production_method


def cp_source(name):
    return JAVA / (name + '.java')


# Compile-only stand-ins for the Android API the ConsolePort classes and ControllerManager call.
STUBS = {    'android/R.java': r'''package android;
public final class R {public static final class layout {public static final int simple_spinner_dropdown_item=17367049;}}''',
    'android/app/Activity.java': r'''package android.app;
public class Activity extends android.content.Context {}''',
    'android/app/AlertDialog.java': r'''package android.app;
import android.content.Context;import android.content.DialogInterface;import android.view.View;import android.widget.Button;
public class AlertDialog implements DialogInterface {
    public static final int BUTTON_POSITIVE=-1,BUTTON_NEGATIVE=-2,BUTTON_NEUTRAL=-3;
    public void show(){} public void dismiss(){}
    public Button getButton(int which){return null;}
    public void setOnDismissListener(DialogInterface.OnDismissListener listener){}
    public static class Builder {
        public Builder(Context context){}
        public Builder setTitle(CharSequence title){return this;}
        public Builder setView(View view){return this;}
        public Builder setPositiveButton(CharSequence text,DialogInterface.OnClickListener listener){return this;}
        public Builder setNegativeButton(CharSequence text,DialogInterface.OnClickListener listener){return this;}
        public Builder setNeutralButton(CharSequence text,DialogInterface.OnClickListener listener){return this;}
        public AlertDialog create(){return new AlertDialog();}
        public AlertDialog show(){return new AlertDialog();}
    }
}''',
    'android/content/Context.java': r'''package android.content;
public abstract class Context {
    public static final String INPUT_SERVICE="input";
    public Object getSystemService(String name){return null;}
    public java.io.File getFilesDir(){return null;}
}''',
    'android/content/DialogInterface.java': r'''package android.content;
public interface DialogInterface {
    interface OnClickListener {void onClick(DialogInterface dialog,int which);}
    interface OnDismissListener {void onDismiss(DialogInterface dialog);}
    void dismiss();
}''',
    'android/graphics/Canvas.java': r'''package android.graphics;
public class Canvas {
    public int save(){return 1;} public void restore(){} public void translate(float dx,float dy){} public void scale(float sx,float sy){}
    public void drawCircle(float cx,float cy,float radius,Paint paint){} public void drawPath(Path path,Paint paint){}
    public void drawText(String text,float x,float y,Paint paint){} public void drawArc(RectF oval,float startAngle,float sweepAngle,boolean useCenter,Paint paint){}
    public void drawRoundRect(RectF rect,float rx,float ry,Paint paint){}
}''',
    'android/graphics/Color.java': r'''package android.graphics;
public class Color {
    public static final int WHITE=0xffffffff,BLACK=0xff000000;
    public static int argb(int a,int r,int g,int b){return a<<24|r<<16|g<<8|b;}
    public static int red(int c){return c>>16&255;} public static int green(int c){return c>>8&255;} public static int blue(int c){return c&255;}
    public static int rgb(int r,int g,int b){return argb(255,r,g,b);}
}''',
    'android/graphics/DashPathEffect.java': r'''package android.graphics;
public class DashPathEffect extends PathEffect {public DashPathEffect(float[] intervals,float phase){}}''',
    'android/graphics/Paint.java': r'''package android.graphics;
public class Paint {
    public static final int ANTI_ALIAS_FLAG=1;
    public enum Style {FILL,STROKE,FILL_AND_STROKE} public enum Cap {BUTT,ROUND,SQUARE} public enum Join {MITER,ROUND,BEVEL} public enum Align {LEFT,CENTER,RIGHT}
    private float size=12;
    public Paint(int flags){}
    public void setStyle(Style s){} public void setStrokeCap(Cap c){} public void setStrokeJoin(Join j){} public void setColor(int c){} public void setAlpha(int a){}
    public void setStrokeWidth(float w){} public void setTextAlign(Align a){} public Typeface setTypeface(Typeface t){return t;} public Shader setShader(Shader s){return s;}
    public PathEffect setPathEffect(PathEffect e){return e;} public void setTextSize(float s){size=s;} public float getTextSize(){return size;}
    public void setShadowLayer(float radius,float dx,float dy,int color){} public void clearShadowLayer(){} public float measureText(String text){return text.length()*size*.5f;}
}''',
    'android/graphics/Path.java': r'''package android.graphics;
public class Path {
    public void moveTo(float x,float y){} public void lineTo(float x,float y){}
    public void cubicTo(float x1,float y1,float x2,float y2,float x3,float y3){} public void close(){} public void reset(){}
    public void arcTo(RectF oval,float startAngle,float sweepAngle,boolean forceMoveTo){}
}''',
    'android/graphics/PathEffect.java': r'''package android.graphics;
public class PathEffect {}''',
    'android/graphics/RadialGradient.java': r'''package android.graphics;
public class RadialGradient extends Shader {public RadialGradient(float centerX,float centerY,float radius,int[] colors,float[] stops,Shader.TileMode tileMode){}}''',
    'android/graphics/RectF.java': r'''package android.graphics;
public class RectF {public float left,top,right,bottom;public void set(float l,float t,float r,float b){left=l;top=t;right=r;bottom=b;}}''',
    'android/graphics/Shader.java': r'''package android.graphics;
public class Shader {public enum TileMode {CLAMP,REPEAT,MIRROR}}''',
    'android/graphics/Typeface.java': r'''package android.graphics;
public class Typeface {public static final int BOLD=1;public static final Typeface DEFAULT=new Typeface();public static Typeface create(Typeface family,int style){return family;}}''',
    'android/hardware/input/InputManager.java': r'''package android.hardware.input;
public final class InputManager {
    public interface InputDeviceListener {void onInputDeviceAdded(int id);void onInputDeviceRemoved(int id);void onInputDeviceChanged(int id);}
    public void registerInputDeviceListener(InputDeviceListener l,android.os.Handler h){} public void unregisterInputDeviceListener(InputDeviceListener l){}
}''',
    'android/os/Handler.java': r'''package android.os;
public class Handler {
    public Handler(Looper looper){}
    public final boolean post(Runnable r){return true;}
    public final boolean postDelayed(Runnable r,long delayMillis){return true;}
    public final void removeCallbacks(Runnable r){}
}''',
    'android/os/Looper.java': r'''package android.os;
public final class Looper {public static Looper getMainLooper(){return null;}}''',
    'android/os/SystemClock.java': r'''package android.os;
public final class SystemClock {public static long uptimeMillis(){return 0;}}''',
    'android/text/Editable.java': r'''package android.text;
public interface Editable extends CharSequence {}''',
    'android/text/InputFilter.java': r'''package android.text;
public interface InputFilter {class LengthFilter implements InputFilter {public LengthFilter(int max){}}}''',
    'android/text/InputType.java': r'''package android.text;
public interface InputType {int TYPE_CLASS_TEXT=1,TYPE_CLASS_NUMBER=2,TYPE_NUMBER_FLAG_DECIMAL=8192;}''',
    'android/view/InputDevice.java': r'''package android.view;
public final class InputDevice {
    public static final int SOURCE_GAMEPAD=0x401,SOURCE_JOYSTICK=0x1000010,SOURCE_DPAD=0x201;
    public boolean supportsSource(int source){return false;}
    public MotionRange getMotionRange(int axis,int source){return null;}
    public static class MotionRange {}
}''',
    'android/view/InputEvent.java': r'''package android.view;
public abstract class InputEvent {public boolean isFromSource(int source){return false;} public InputDevice getDevice(){return null;} public int getDeviceId(){return 0;}}''',
    'android/view/KeyEvent.java': r'''package android.view;
public class KeyEvent extends InputEvent {public static final int ACTION_DOWN=0,ACTION_UP=1;public int getKeyCode(){return 0;} public int getAction(){return 0;} public int getRepeatCount(){return 0;}}''',
    'android/view/MotionEvent.java': r'''package android.view;
public class MotionEvent extends InputEvent {
    public static final int ACTION_MOVE=2,AXIS_X=0,AXIS_Y=1,AXIS_Z=11,AXIS_RX=12,AXIS_RY=13,AXIS_RZ=14,AXIS_HAT_X=15,AXIS_HAT_Y=16,AXIS_LTRIGGER=17,AXIS_RTRIGGER=18,AXIS_GAS=22,AXIS_BRAKE=23;
    public int getAction(){return 0;} public float getAxisValue(int axis){return 0;} public int getSource(){return 0;}
}''',
    'android/view/View.java': r'''package android.view;
import android.content.Context;import android.graphics.Canvas;
public class View {
    public static final int VISIBLE=0,INVISIBLE=4,GONE=8,IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS=4;
    public interface OnClickListener {void onClick(View v);}
    private int visibility;private float alpha=1;
    public View(Context context){}
    public void setWillNotDraw(boolean b){} public void setClickable(boolean b){} public void setFocusable(boolean b){} public void setImportantForAccessibility(int mode){}
    public void invalidate(){} public void postInvalidateOnAnimation(){} public final int getWidth(){return 1280;} public final int getHeight(){return 720;}
    protected void onDraw(Canvas canvas){} protected void onSizeChanged(int w,int h,int oldw,int oldh){}
    public void setVisibility(int v){visibility=v;} public int getVisibility(){return visibility;} public void setAlpha(float a){alpha=a;} public float getAlpha(){return alpha;}
    public void setOnClickListener(OnClickListener l){} public void setPadding(int l,int t,int r,int b){}
}''',
    'android/view/ViewGroup.java': r'''package android.view;
public abstract class ViewGroup extends View {
    public ViewGroup(android.content.Context c){super(c);}
    public static class LayoutParams {public LayoutParams(int w,int h){}}
    public void addView(View child){} public void addView(View child,int index,LayoutParams params){} public void removeAllViews(){}
}''',
    'android/widget/AdapterView.java': r'''package android.widget;
public abstract class AdapterView<T> extends android.view.ViewGroup {
    public AdapterView(android.content.Context c){super(c);}
    public interface OnItemSelectedListener {void onItemSelected(AdapterView<?> parent,android.view.View view,int position,long id);void onNothingSelected(AdapterView<?> parent);}
    public void setOnItemSelectedListener(OnItemSelectedListener l){} public void setSelection(int position){}
}''',
    'android/widget/ArrayAdapter.java': r'''package android.widget;
public class ArrayAdapter<T> implements SpinnerAdapter {public ArrayAdapter(android.content.Context c,int resource,java.util.List<T> objects){}}''',
    'android/widget/Button.java': r'''package android.widget;
public class Button extends TextView {public Button(android.content.Context c){super(c);}}''',
    'android/widget/CheckBox.java': r'''package android.widget;
public class CheckBox extends CompoundButton {public CheckBox(android.content.Context c){super(c);}}''',
    'android/widget/CompoundButton.java': r'''package android.widget;
public abstract class CompoundButton extends Button {
    public interface OnCheckedChangeListener {void onCheckedChanged(CompoundButton buttonView,boolean isChecked);}
    public CompoundButton(android.content.Context c){super(c);}
    public void setChecked(boolean b){} public boolean isChecked(){return false;} public void setOnCheckedChangeListener(OnCheckedChangeListener l){}
}''',
    'android/widget/EditText.java': r'''package android.widget;
public class EditText extends TextView {public EditText(android.content.Context c){super(c);} public android.text.Editable getText(){return null;}}''',
    'android/widget/FrameLayout.java': r'''package android.widget;
public class FrameLayout extends android.view.ViewGroup {public FrameLayout(android.content.Context c){super(c);} public static class LayoutParams extends android.view.ViewGroup.LayoutParams {public LayoutParams(int w,int h){super(w,h);}}}''',
    'android/widget/LinearLayout.java': r'''package android.widget;
public class LinearLayout extends android.view.ViewGroup {public static final int HORIZONTAL=0,VERTICAL=1;public LinearLayout(android.content.Context c){super(c);} public void setOrientation(int o){}}''',
    'android/widget/ScrollView.java': r'''package android.widget;
public class ScrollView extends FrameLayout {public ScrollView(android.content.Context c){super(c);}}''',
    'android/widget/Spinner.java': r'''package android.widget;
public class Spinner extends AdapterView<SpinnerAdapter> {public Spinner(android.content.Context c){super(c);} public void setAdapter(SpinnerAdapter a){}}''',
    'android/widget/SpinnerAdapter.java': r'''package android.widget;
public interface SpinnerAdapter {}''',
    'android/widget/TextView.java': r'''package android.widget;
public class TextView extends android.view.View {
    public TextView(android.content.Context c){super(c);}
    public final void setText(CharSequence t){} public void setAllCaps(boolean b){} public void setSingleLine(boolean b){} public void setHint(CharSequence h){}
    public void setInputType(int t){} public void setFilters(android.text.InputFilter[] f){} public void setTextSize(float s){} public void setTextColor(int c){}
}''',
    'android/widget/Toast.java': r'''package android.widget;
public class Toast {public static final int LENGTH_SHORT=0,LENGTH_LONG=1;public static Toast makeText(android.content.Context c,CharSequence text,int duration){return new Toast();} public void show(){}}''',
}

HARNESS = r'''package io.github.russianranger.cohclientinteractive;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;

/** Desktop checks of the ConsolePort controller layer: the shipped classes, Android stand-ins only for views. */
public final class CpDesktopTest {
    static void need(boolean value,String why){if(!value)throw new AssertionError(why);}
    static void refused(Runnable attempt,String why){try{attempt.run();}catch(IllegalArgumentException expected){return;}throw new AssertionError("accepted: "+why);}

    /** ControllerInput.Sink that records every edge. */
    static final class Record implements ControllerInput.Sink {
        final List<String> out=new ArrayList<>();int wheel;
        public void button(String action,boolean down){out.add(action+(down?"+":"-"));}
        public void pointer(float dx,float dy){}
        public void wheel(int amount){wheel+=amount;out.add("wheel"+amount);}
        List<String> take(){List<String> copy=new ArrayList<>(out);out.clear();return copy;}
    }
    static final class Clock implements CpInput.Clock {long t=1000;public long now(){return t;}}

    static void actions(){
        need(CpAction.find("jump").hold&&CpAction.find("jump").target.equals("+up"),"jump holds +up");
        need(!CpAction.find("autorun").hold&&CpAction.find("autorun").target.equals("++autorun"),"autorun toggles");
        need(CpAction.find("slot:1").target.equals("powexec_slot 1")&&CpAction.find("altslot:10").target.equals("powexec_altslot 10")
            &&CpAction.find("alt2slot:3").target.equals("powexec_alt2slot 3"),"tray commands");
        need(CpAction.find("slot:0")==null&&CpAction.find("slot:11")==null&&CpAction.find("slot:01")==null&&CpAction.find("slot:")==null,"slot range");
        need(CpAction.find("slot:4").trayKind()==0&&CpAction.find("altslot:4").trayKind()==1&&CpAction.find("alt2slot:4").trayKind()==2&&CpAction.find("alt2slot:4").traySlot()==4,"tray kind");
        need(CpAction.find("power:Fire Blast").target.equals("powexec_name Fire Blast")&&CpAction.find("power:Fire Blast").powerName().equals("Fire Blast"),"power by name");
        need(CpAction.find("power:Sprint").icon.equals("sprint")&&CpAction.find("power:Fire Blast").icon.equals("star"),"power icons");
        need(CpAction.find("insp:Respite").target.equals("inspexec_name Respite"),"inspiration");
        need(CpAction.find("ring:travel").kind==CpAction.Kind.RING&&CpAction.find("ring:nope")==null,"rings");
        need(CpAction.find("native:MouseLeft").kind==CpAction.Kind.NATIVE&&CpAction.find("native:TextEntry").target.equals("TextEntry"),"natives");
        // 0.13.99: the keyboard for a chat line; both keyboards say what they type into.
        need(CpAction.find("native:ChatEntry").target.equals("ChatEntry")&&CpAction.find("native:ChatEntry").label.startsWith("Keyboard")
            &&CpAction.find("native:TextEntry").label.startsWith("Keyboard")&&CpAction.find("native:ChatEntry").icon.equals("keyboard")
            &&ControllerInput.isCommand("ChatEntry")&&ControllerInput.ACTIONS.contains("ChatEntry"),"keyboard actions");
        need(CpAction.find("window:powerlist").target.equals("toggle powerlist")&&CpAction.find("window:badge").target.equals("toggle badge"),"window names");
        need(CpAction.find("interact").target.equals("interact_nearest")&&!CpAction.find("interact").needs.isEmpty(),"interact needs 0139");
        for(String bad:new String[]{null,"","x","power:","power: Fire","power:Fire ","power:Fire  Blast","power:Fire\"Blast","power:a$$b","power:Fire;Blast","insp:Lu\\ck","nope:1","window:nope"})
            need(CpAction.find(bad)==null,"refused id "+bad);
        need(CpAction.nameProblem("Dramatic Improvement")==null&&CpAction.nameProblem("Kheldian's Grace")==null&&CpAction.nameProblem(new String(new char[41]).replace('\0','a'))!=null,"names");
        Set<String> ids=new HashSet<>();
        for(CpAction a:CpAction.catalog()){need(ids.add(a.id),"duplicate "+a.id);need(CpAction.find(a.id)!=null,"catalog id "+a.id);
            if(a.kind==CpAction.Kind.COMMAND)need(CpBindFile.safeCommand(a.target),"safe "+a.target);
            if(a.hold)need(a.target.equals("+up"),"only jump holds: "+a.id);}
        // 4 rings, 30 tray slots, 41 built-ins (5 movement, 8 targeting, 10 windows, 8 pets, 10 natives), 8 small inspirations.
        need(CpAction.catalog().size()==83,"catalog size "+CpAction.catalog().size());
        System.out.println("actions ok");
    }

    static void scheme(){
        CpScheme d=CpScheme.defaults();
        need(d.action("A",0).equals("jump")&&d.action("A",1).equals("slot:1")&&d.action("A",2).equals("altslot:1")&&d.action("A",3).equals("alt2slot:1"),"A sets");
        need(d.action("DpadUp",0).equals("ring:travel")&&d.action("DpadRight",0).equals("ring:pets")&&d.action("DpadDown",0).equals("ring:windows")&&d.action("DpadLeft",0).equals("ring:insp"),"D-pad rings");
        need(d.action("DpadUp",1).equals("slot:5")&&d.action("DpadRight",1).equals("slot:6")&&d.action("DpadDown",1).equals("slot:7")&&d.action("DpadLeft",1).equals("slot:8"),"D-pad slots clockwise");
        need(d.action("L1",3)==null&&d.action("L3",1).equals("native:ChatEntry")&&d.action("Select",0).equals("window:map"),"other defaults");
        need(d.slice("travel",0).equals("power:Sprint")&&d.slice("windows",1).equals("window:powerlist")&&d.slice("insp",7).equals("insp:Awaken"),"ring defaults");
        // Owner, 2026-12-03: "a function to bring up the keyboard in one of the radial menus": the top of the Windows ring.
        need(d.slice("windows",0).equals("native:ChatEntry"),"the keyboard is in the Windows ring");
        // A scheme saved by the staged version (TextEntry on LT + L3, the map in the ring) still loads.
        CpScheme old=CpScheme.parse(d.toJson().replace("[\"autorun\", \"native:ChatEntry\", null, null]","[\"autorun\", \"native:TextEntry\", null, null]")
            .replace("\"windows\": [\"native:ChatEntry\"","\"windows\": [\"window:map\""));
        need(old.action("L3",1).equals("native:TextEntry")&&old.slice("windows",0).equals("window:map"),"an earlier scheme loads");
        need(d.hud&&d.swap&&d.petals&&d.hold&&d.pointerWake&&d.scale==1f&&d.opacity==.9f,"default settings");
        String json=d.toJson();CpScheme back=CpScheme.parse(json);
        need(back.toJson().equals(json)&&back.buttons.equals(d.buttons)&&back.rings.equals(d.rings),"round trip");
        CpScheme.Draft draft=new CpScheme.Draft(d);draft.buttons.get("B").set(1,"power:Fire Blast");draft.swap=false;draft.scale=1.2f;
        CpScheme edited=CpScheme.parse(draft.build().toJson());
        need(edited.action("B",1).equals("power:Fire Blast")&&!edited.swap&&edited.scale==1.2f,"edited round trip");
        refused(()->CpScheme.parse(json.replace("\"format\": 1","\"format\": 2")),"format");
        refused(()->CpScheme.parse(json.replace("\"jump\"","\"leap\"")),"unknown action");
        refused(()->CpScheme.parse(json.replace("\"Select\": [","\"Back\": [")),"unknown button");
        refused(()->CpScheme.parse(json.replace("\"power:Sprint\"","\"ring:pets\"")),"ring in a ring");
        refused(()->CpScheme.parse(json.replace("\"scale\": 1.0","\"scale\": 3.0")),"scale");
        refused(()->CpScheme.parse(json.replace("\"hud\": true","\"hud\": 1")),"boolean");
        refused(()->CpScheme.parse(json+"x"),"trailing");
        refused(()->CpScheme.parse(json.replace("\"rings\": {","\"extra\": 1, \"rings\": {")),"extra key");
        refused(()->CpScheme.parse(json.replace("[\"autorun\", \"native:ChatEntry\", null, null]","[\"autorun\", null, null]")),"three sets");
        System.out.println("scheme ok");
    }

    static void files()throws IOException{
        File dir=Files.createTempDirectory("cp-scheme").toFile();
        File f=new File(dir,CpScheme.FILE_NAME);
        need(CpScheme.load(f)==null,"absent");
        CpScheme.defaults().save(f);
        need(CpScheme.load(f).toJson().equals(CpScheme.defaults().toJson())&&!new File(dir,CpScheme.FILE_NAME+".tmp").exists(),"saved atomically");
        try(FileOutputStream out=new FileOutputStream(f)){out.write(new byte[CpScheme.MAX_BYTES+1]);}
        try{CpScheme.load(f);throw new AssertionError("oversized accepted");}catch(IOException expected){}
        try{CpScheme.defaults().save(new File(new File(dir,"missing"),"x.json"));throw new AssertionError("missing folder accepted");}catch(IOException expected){}
        System.out.println("files ok");
    }

    static void bindFile(){
        List<String> pool=CpBindFile.POOL;
        need(pool.size()==72&&new HashSet<>(pool).size()==72,"pool of 72");
        for(String chord:pool){
            need(!chord.contains("Alt"),"no ALT "+chord);
            need(!chord.equals("ShiftLeft+F10"),"no SHIFT+F10");
            need(!(chord.startsWith("ShiftLeft+Digit")),"no SHIFT digits");
            need(!chord.matches(".*\\+Key[WASD]"),"no movement letters "+chord);
            need(!chord.matches("ControlLeft\\+Key[CVXZM]"),"no edit shortcuts or carriage return "+chord);
            for(String atom:chord.split("\\+"))need(ControllerInput.ACTIONS.contains(atom)&&ControllerBridge.keysym(atom)!=0,"bridge atom "+atom);
        }
        need(CpBindFile.cohKey("ControlLeft+F1").equals("CTRL+F1")&&CpBindFile.cohKey("ShiftLeft+KeyQ").equals("SHIFT+Q")&&CpBindFile.cohKey("ControlLeft+Digit0").equals("CTRL+0"),"key names");
        CpBindFile.Result r=CpBindFile.generate(CpScheme.defaults());
        need(r.unassigned.isEmpty(),"defaults fit: "+r.unassigned);
        // One line per pool chord, then the fixed line: Left Ctrl alone is "+alt2tray" in the game's default
        // profile (upstream/i24/data/menu/defaultkey/defaultkeybindings.kb), which every Ctrl chord would flash.
        need(r.lines.size()==73&&r.lines.get(72).equals("LCTRL \"nop\"")&&CpBindFile.FIXED.equals(Collections.singletonList("LCTRL \"nop\"")),"a line per pool chord and the fixed line");
        need(r.chordFor("jump").equals("ControlLeft+F1"),"first command, first chord: "+r.chordFor("jump"));
        need(r.chordFor("ring:travel")==null&&r.chordFor("native:MouseLeft")==null&&r.chordFor(null)==null,"no chord for rings or natives");
        need(r.chordFor("window:map")!=null&&r.chordFor("window:map").equals(r.chords.get("toggle map")),"one chord per command (map is on Select and in a ring)");
        Set<String> keys=new HashSet<>();int nops=0;
        for(String line:r.lines.subList(0,72)){
            need(line.matches("(CTRL|SHIFT)\\+[A-Z0-9]+ \"[\\x20-\\x7e&&[^\"$]]+\""),"line shape: "+line);
            need(keys.add(line.substring(0,line.indexOf(' '))),"one line per key");
            if(line.endsWith(" \"nop\""))nops++;
        }
        need(nops==72-r.chords.size(),"unused chords bind nop");
        String text=r.text();
        need(text.endsWith("\n")&&!text.contains("\n\n")&&!text.contains("#")&&text.equals(new String(r.bytes(),StandardCharsets.US_ASCII)),"no blank or comment lines");
        need(text.contains("CTRL+F1 \"+up\"\n")&&text.contains("\"powexec_slot 1\"")&&text.contains("\"toggle powerlist\"")&&text.contains("\"interact_nearest\""),"commands present");
        CpScheme.Draft many=new CpScheme.Draft(CpScheme.defaults());int n=0;
        for(String b:CpScheme.BUTTONS)for(int set=0;set<4;set++)many.buttons.get(b).set(set,"power:Power "+(char)('A'+n/26)+(char)('A'+n++%26));
        CpBindFile.Result over=CpBindFile.generate(many.build());
        need(!over.unassigned.isEmpty()&&over.lines.size()==73&&over.chords.size()==72,"too many commands: the pool is used, the rest is reported");
        need(!CpBindFile.safeCommand("a\"b")&&!CpBindFile.safeCommand("a$$b")&&!CpBindFile.safeCommand("")&&CpBindFile.safeCommand("powexec_name Fire Blast"),"safe commands");
        System.out.println("bindfile ok");
    }

    static CpInput input(Record sink,Clock clock){CpInput in=new CpInput(sink,null,clock);in.configure(CpScheme.defaults());in.activate(true);return in;}
    static void press(CpInput in,String source){in.value(source,1f);}
    static void release(CpInput in,String source){in.value(source,0f);}

    static void inputs(){
        Record sink=new Record();Clock clock=new Clock();CpInput in=input(sink,clock);
        CpBindFile.Result binds=in.binds();
        // Jump holds its chord while A is held; the key goes up before the modifier.
        press(in,"A");need(sink.take().equals(Arrays.asList("ControlLeft+","F1+")),"jump down");
        clock.t+=500;in.tick();need(sink.take().isEmpty(),"held while A is held");
        release(in,"A");need(sink.take().equals(Arrays.asList("F1-","ControlLeft-")),"jump up, key first");
        // A command that is not held: up after TAP_MS whatever the button does.
        press(in,"B");String[] unselect=binds.chordFor("unselect").split("\\+");
        need(sink.take().equals(Arrays.asList(unselect[0]+"+",unselect[1]+"+")),"unselect down");
        clock.t+=CpInput.TAP_MS-1;in.tick();need(sink.take().isEmpty(),"not before TAP_MS");
        clock.t+=1;in.tick();need(sink.take().equals(Arrays.asList(unselect[1]+"-",unselect[0]+"-")),"released after TAP_MS");
        release(in,"B");need(sink.take().isEmpty(),"button up: nothing left");
        // One chord at a time: a new chord releases the held one first.
        press(in,"A");sink.take();press(in,"X");
        String[] interact=binds.chordFor("interact").split("\\+");
        need(sink.take().equals(Arrays.asList("F1-","ControlLeft-",interact[0]+"+",interact[1]+"+")),"old chord up before the new one");
        release(in,"A");need(sink.take().isEmpty(),"A up after its chord was taken");
        clock.t+=100;in.tick();sink.take();release(in,"X");
        // Triggers: analog hysteresis 35 % / 20 %, sets.
        in.value("L2",.3f);need(in.set()==0,"30 % is not a press");
        in.value("L2",.4f);need(in.set()==1,"LT set");
        in.value("L2",.25f);need(in.set()==1,"held above 20 %");
        in.value("R2",1f);need(in.set()==3,"LT + RT set");
        press(in,"A");String[] alt2=binds.chordFor("alt2slot:1").split("\\+");
        need(sink.take().equals(Arrays.asList(alt2[0]+"+",alt2[1]+"+")),"LT+RT+A: third tray slot 1");
        clock.t+=100;in.tick();sink.take();release(in,"A");
        in.value("L2",.15f);need(in.set()==2,"RT set after LT lets go");
        in.value("R2",0f);need(in.set()==0,"no set");
        sink.take();
        // A native in a set: LT + L3 opens the keyboard once.
        in.value("L2",1f);press(in,"L3");need(sink.take().equals(Collections.singletonList("ChatEntry+")),"keyboard");release(in,"L3");
        // Nothing bound: no output, a hint.
        press(in,"R3");need(sink.take().isEmpty()&&in.hint().contains("LT + R3"),"unbound hint: "+in.hint());release(in,"R3");
        in.value("L2",0f);clock.t+=CpInput.HINT_MS;in.tick();need(in.hint().isEmpty(),"hint expires");
        // Start always opens the menu.
        press(in,"Start");need(sink.take().equals(Collections.singletonList("ClientMenu+")),"menu");release(in,"Start");
        // Releasing everything (capture off) lets the held chord go.
        press(in,"A");sink.take();in.activate(false);need(sink.take().equals(Arrays.asList("F1-","ControlLeft-")),"capture off releases");
        press(in,"A");need(sink.take().isEmpty(),"inactive: nothing");
        System.out.println("inputs ok");
    }

    static void rings(){
        Record sink=new Record();Clock clock=new Clock();CpInput in=input(sink,clock);CpBindFile.Result binds=in.binds();
        // Hold: press, point up, release: slice 0 (Sprint), tapped.
        press(in,"DpadUp");need(in.ring()!=null&&in.ring().id.equals("travel")&&sink.take().isEmpty(),"ring opens");
        need(!in.point(.2f,-.2f)||in.ring().selected==-1,"small deflection selects nothing");
        need(in.point(0f,-1f)&&in.ring().selected==0,"up is slice 0");
        need(in.point(1f,0f)&&in.ring().selected==2&&in.point(0f,1f)&&in.ring().selected==4&&in.point(-1f,0f)&&in.ring().selected==6,"right 2, down 4, left 6");
        in.point(.7f,-.7f);need(in.ring().selected==1,"up-right is slice 1");
        in.point(0f,-1f);clock.t+=600;release(in,"DpadUp");
        String[] sprint=binds.chordFor("power:Sprint").split("\\+");
        need(in.ring()==null&&sink.take().equals(Arrays.asList(sprint[0]+"+",sprint[1]+"+")),"release uses Sprint");
        clock.t+=CpInput.TAP_MS;in.tick();need(sink.take().equals(Arrays.asList(sprint[1]+"-",sprint[0]+"-")),"slice chord is a tap");
        need(!in.point(0f,-1f),"no ring: the stick is the cursor's");
        // Held long without pointing: closes, nothing sent.
        press(in,"DpadUp");clock.t+=CpInput.RING_TAP_MS+10;release(in,"DpadUp");need(in.ring()==null&&sink.take().isEmpty(),"long hold, no point: closed");
        // A quick tap leaves it open: the D-pad points, A uses.
        press(in,"DpadDown");clock.t+=100;release(in,"DpadDown");need(in.ring()!=null&&in.ring().sticky,"tap: sticky");
        press(in,"DpadRight");release(in,"DpadRight");need(in.ring().selected==2,"D-pad points in a sticky ring");
        press(in,"A");String[] enh=binds.chordFor("window:enhancements").split("\\+");
        need(in.ring()==null&&sink.take().equals(Arrays.asList(enh[0]+"+",enh[1]+"+")),"A uses slice 2 (Enhancements)");
        release(in,"A");clock.t+=CpInput.TAP_MS;in.tick();sink.take();
        // The keyboard is the top slice of the Windows ring: hold D-pad down, point up, let go.
        press(in,"DpadDown");in.point(0f,-1f);clock.t+=600;release(in,"DpadDown");
        need(in.ring()==null&&sink.take().equals(Collections.singletonList("ChatEntry+")),"the Windows ring's top slice opens the keyboard");
        // B closes; the opener closes a sticky ring; LT does not change a ring.
        press(in,"DpadLeft");release(in,"DpadLeft");press(in,"B");need(in.ring()==null&&sink.take().isEmpty(),"B closes");release(in,"B");
        press(in,"DpadLeft");release(in,"DpadLeft");press(in,"DpadLeft");need(in.ring()==null,"opener closes a sticky ring");release(in,"DpadLeft");
        // Tap mode (hold off): every ring is sticky.
        CpScheme.Draft d=new CpScheme.Draft(CpScheme.defaults());d.hold=false;in.configure(d.build());
        press(in,"DpadUp");need(in.ring().sticky,"tap mode");press(in,"A");need(in.ring()==null&&sink.take().isEmpty(),"A without a slice closes");
        System.out.println("rings ok");
    }

    static void pointer(){
        Record sink=new Record();Clock clock=new Clock();CpInput in=input(sink,clock);
        in.pointerActivity();need(in.pointerAwake(),"awake");
        press(in,"A");need(sink.take().equals(Collections.singletonList("MouseLeft+")),"A clicks");release(in,"A");need(sink.take().equals(Collections.singletonList("MouseLeft-")),"click up");
        press(in,"B");need(sink.take().equals(Collections.singletonList("Escape+")),"B is Escape");release(in,"B");need(sink.take().equals(Collections.singletonList("Escape-")),"Escape up");
        in.value("L2",1f);press(in,"A");need(sink.take().get(0).startsWith(in.binds().chordFor("slot:1").split("\\+")[0]),"a trigger keeps the set");
        clock.t+=100;in.tick();release(in,"A");in.value("L2",0f);sink.take();
        clock.t+=CpInput.POINTER_AWAKE_MS;in.tick();need(!in.pointerAwake(),"sleeps after 4 s");
        press(in,"A");need(sink.take().equals(Arrays.asList("ControlLeft+","F1+")),"A jumps again");release(in,"A");sink.take();
        in.setDialogOpen(true);need(in.pointerAwake(),"a dialog wakes it");
        // The jump chord is still inside its 80 ms: it goes up before the click, so the click is never a Ctrl-click.
        press(in,"A");need(sink.take().equals(Arrays.asList("F1-","ControlLeft-","MouseLeft+")),"A clicks in a dialog, after the chord is up");release(in,"A");sink.take();
        in.setDialogOpen(false);
        // Menus (login, character list, creator, level-up): pointer buttons, no chords, no rings, no sets.
        in.setMenus(true);need(in.menus()&&!in.pointerAwake()&&in.set()==0,"menus");
        press(in,"A");need(sink.take().equals(Collections.singletonList("MouseLeft+")),"menus: A clicks");release(in,"A");need(sink.take().equals(Collections.singletonList("MouseLeft-")),"menus: click up");
        press(in,"B");release(in,"B");need(sink.take().equals(Arrays.asList("Escape+","Escape-")),"menus: B is Escape");
        press(in,"X");release(in,"X");need(sink.take().equals(Collections.singletonList("SendEnter+")),"menus: X is Enter");
        press(in,"Y");release(in,"Y");press(in,"L3");release(in,"L3");need(sink.take().equals(Arrays.asList("TextEntry+","TextEntry+")),"menus: Y and L3 open the text dialog");
        press(in,"DpadUp");need(in.ring()==null&&sink.take().equals(Collections.singletonList("ArrowUp+")),"menus: the D-pad is the arrow keys, no ring");release(in,"DpadUp");sink.take();
        in.value("L2",1f);press(in,"A");need(in.set()==0&&sink.take().equals(Collections.singletonList("MouseLeft+")),"menus: a trigger changes nothing");release(in,"A");in.value("L2",0f);sink.take();
        press(in,"R1");release(in,"R1");need(sink.take().isEmpty()&&in.hint().isEmpty(),"menus: other buttons do nothing");
        press(in,"Start");need(sink.take().equals(Collections.singletonList("ClientMenu+")),"menus: Start opens the options menu");release(in,"Start");
        need(!in.point(0f,-1f),"menus: the right stick is the cursor's");
        // Leaving the menus with a button down: its output ends with the button; the next press is the scheme's again.
        press(in,"A");sink.take();in.setMenus(false);release(in,"A");need(sink.take().equals(Collections.singletonList("MouseLeft-")),"a held click ends with its button");
        press(in,"A");need(sink.take().equals(Arrays.asList("ControlLeft+","F1+")),"in the world again: A jumps");
        // Entering the menus lets a held chord go and closes a ring.
        in.setMenus(true);need(sink.take().equals(Arrays.asList("F1-","ControlLeft-")),"menus let the chord go");release(in,"A");in.setMenus(false);
        press(in,"DpadUp");need(in.ring()!=null,"ring");in.setMenus(true);need(in.ring()==null,"menus close a ring");release(in,"DpadUp");in.setMenus(false);sink.take();
        CpScheme.Draft d=new CpScheme.Draft(CpScheme.defaults());d.pointerWake=false;in.configure(d.build());
        need(!in.pointerAwake(),"setting off");
        System.out.println("pointer ok");
    }

    /** Through the real ControllerBridge: modifiers first, Shift letters upper case, the gates. */
    static void bridge(){
        final List<String> sent=new ArrayList<>();final ClientInput.KeyOwners owners=new ClientInput.KeyOwners();
        final ClientInput.KeySender sender=(key,down)->{sent.add(Integer.toHexString(key)+(down?"+":"-"));return true;};
        final boolean[] open={true};final List<String> commands=new ArrayList<>();
        ControllerBridge bridge=new ControllerBridge(new ControllerBridge.Target(){
            public boolean keysOpen(){return open[0];} public boolean walkOpen(){return true;}
            public boolean holds(int owner){return owners.contains(owner);}
            public void press(int owner,int keysym){owners.press(owner,keysym,sender);}
            public void release(int owner){owners.release(owner,sender);}
            public void mouse(int button,boolean down){sent.add("mouse"+button+(down?"+":"-"));}
            public void pointer(float dx,float dy){} public void wheel(int amount){} public void command(String action){commands.add(action);}
        });
        Clock clock=new Clock();CpInput in=new CpInput(bridge,null,clock);in.configure(CpScheme.defaults());in.activate(true);
        in.value("A",1f);need(sent.equals(Arrays.asList("ffe3+","ffbe+")),"Ctrl then F1: "+sent);
        clock.t+=100;in.value("A",0f);need(sent.subList(2,4).equals(Arrays.asList("ffbe-","ffe3-")),"F1 then Ctrl up: "+sent);
        sent.clear();
        // A ring slice that got a SHIFT+letter chord sends the upper-case letter.
        String windowsChord=null;int slice=-1;
        for(int i=0;i<8;i++){String c=in.binds().chordFor(CpScheme.defaults().slice("windows",i));if(c!=null&&c.startsWith("ShiftLeft+Key")){windowsChord=c;slice=i;break;}}
        need(windowsChord!=null,"the windows ring uses SHIFT letters");
        in.value("DpadDown",1f);clock.t+=100;in.value("DpadDown",0f);
        // Point at the slice with the right stick: angle of slice i.
        double a=Math.toRadians(-90+slice*45);in.point((float)Math.cos(a),(float)Math.sin(a));in.value("A",1f);
        int letter=windowsChord.charAt(windowsChord.length()-1);
        need(sent.equals(Arrays.asList("ffe1+",Integer.toHexString(letter)+"+")),"Shift then upper-case "+(char)letter+": "+sent);
        in.value("A",0f);clock.t+=CpInput.TAP_MS;in.tick();
        need(sent.subList(2,4).equals(Arrays.asList(Integer.toHexString(letter)+"-","ffe1-")),"letter then Shift up: "+sent);
        // Closed gate: nothing reaches the game; the menu command still fires.
        sent.clear();open[0]=false;in.value("B",1f);need(sent.isEmpty(),"gate closed: no keys");in.value("B",0f);clock.t+=CpInput.TAP_MS;in.tick();
        in.value("Start",1f);need(commands.equals(Collections.singletonList("ClientMenu")),"menu command");
        // ControllerInput's base layer: the sticks from Main, no buttons; it validates.
        List<ControllerInput.Layer> base=CpInput.baseLayers(ControllerInput.defaults());
        ControllerInput.validate(base,.18f,550f);
        need(base.get(0).bindings.get("LeftUp").equals("KeyW")&&base.get(0).bindings.get("RightLeft").equals("PointerLeft")&&base.get(0).bindings.get("A").equals("None")&&base.get(0).bindings.get("Start").equals("None"),"base layer");
        Map<String,String> odd=ControllerInput.defaults();odd.put("LeftUp","HoldLayer2");
        need(CpInput.baseLayers(odd).get(0).bindings.get("LeftUp").equals("None"),"no layer switches in the base layer");
        System.out.println("bridge ok");
    }

    static void hudState(){
        String text="COHHUD 1\nseq 17\nui 1\ntray 0 1\ntray 1 2\ntray 2 3\nslot 0 3 640 1 Fire Blast\nslot 1 10 1000 6 Hasten\nslot 2 1 0 4 Aid  Self\nnewthing 1\nend\n";
        CpHudState s=CpHudState.parse(text.getBytes(StandardCharsets.UTF_8));
        need(s!=null&&s.seq==17&&s.dialog&&s.tray(1)==2,"header");
        need("Fire Blast".equals(s.name(0,3))&&s.ready(0,3)==640&&s.flags(0,3)==CpHudState.FLAG_ACTIVE,"slot 0 3");
        need(s.ready(0,4)==1000&&s.name(0,4)==null&&s.flags(1,10)==6,"empty slot is ready");
        need(Arrays.equals(s.find("hasten"),new int[]{1,10})&&s.find("Nope")==null,"find by name");
        need(Arrays.equals(s.locate(CpAction.find("altslot:10")),new int[]{1,10})&&Arrays.equals(s.locate(CpAction.find("power:Fire Blast")),new int[]{0,3})&&s.locate(CpAction.find("jump"))==null,"locate");
        need(CpHudState.parse(text.replace("end\n","").getBytes(StandardCharsets.UTF_8))==null,"no end");
        need(CpHudState.parse(text.replace("COHHUD 1","COHHUD 2").getBytes(StandardCharsets.UTF_8))==null,"version");
        need(CpHudState.parse(text.replace("seq 17","seq x").getBytes(StandardCharsets.UTF_8))==null,"bad seq");
        need(CpHudState.parse(text.replace("slot 0 3 640 1","slot 0 3 2000 1").getBytes(StandardCharsets.UTF_8)).name(0,3)==null,"out of range ignored");
        need(CpHudState.parse(new byte[0])==null&&CpHudState.parse(new byte[CpHudState.MAX_BYTES+1])==null,"sizes");
        need(CpHudState.parse("COHHUD 1\r\nseq 2\r\nui 0\r\nend\r\n".getBytes(StandardCharsets.UTF_8)).seq==2,"CRLF");
        // The game line (0.13.99): in the world or in a full-screen menu, and which hero.
        need(!s.gameKnown&&!s.inGame&&s.heroId==0,"no game line: unknown");
        CpHudState g=CpHudState.parse(text.replace("ui 1\n","game 1 12\nui 1\n").getBytes(StandardCharsets.UTF_8));
        need(g.gameKnown&&g.inGame&&g.heroId==12&&g.dialog,"in the world");
        CpHudState m=CpHudState.parse("COHHUD 1\nseq 3\ngame 0 0\nui 1\nend\n".getBytes(StandardCharsets.UTF_8));
        need(m.gameKnown&&!m.inGame&&m.heroId==0&&!m.dialog,"a menu: no hero, and no dialog there either");
        for(String bad:new String[]{"game 2 1","game 1 -4","game 1","game 1 2 3"}){
            CpHudState b=CpHudState.parse(("COHHUD 1\nseq 3\n"+bad+"\nui 0\nend\n").getBytes(StandardCharsets.UTF_8));
            need(b!=null&&!b.gameKnown,"malformed game line ignored: "+bad);}
        need(CpHudState.parse("COHHUD 1\nseq 3\ngame 1 x\nui 0\nend\n".getBytes(StandardCharsets.UTF_8))==null,"a game line with a bad number refuses the file");
        need(!CpHudState.EMPTY.gameKnown,"empty");
        System.out.println("hudstate ok");
    }

    static void svg(){
        final float[] box={Float.MAX_VALUE,Float.MAX_VALUE,-Float.MAX_VALUE,-Float.MAX_VALUE};final int[] count={0};
        CpSvgPath.Builder b=new CpSvgPath.Builder(){
            void p(float x,float y){box[0]=Math.min(box[0],x);box[1]=Math.min(box[1],y);box[2]=Math.max(box[2],x);box[3]=Math.max(box[3],y);count[0]++;}
            public void moveTo(float x,float y){p(x,y);} public void lineTo(float x,float y){p(x,y);}
            public void cubicTo(float x1,float y1,float x2,float y2,float x,float y){p(x,y);} public void close(){}
        };
        Map<String,String> all=new LinkedHashMap<>(CpIcons.ICONS);all.putAll(CpIcons.CHEVRONS);all.put("lock",CpIcons.LOCK);all.put("keyboard",CpIcons.KEYBOARD);
        for(Map.Entry<String,String> e:all.entrySet()){
            box[0]=box[1]=Float.MAX_VALUE;box[2]=box[3]=-Float.MAX_VALUE;count[0]=0;
            CpSvgPath.parse(e.getValue(),b);
            need(count[0]>=2&&box[0]>=-.5f&&box[1]>=-.5f&&box[2]<=24.5f&&box[3]<=24.5f,"icon "+e.getKey()+" stays in 24x24: "+Arrays.toString(box));
        }
        need(CpIcons.ICONS.size()==55&&CpIcons.CHEVRONS.size()==4&&CpIcons.get("nope").equals(CpIcons.ICONS.get("star"))&&CpIcons.get("keyboard").equals(CpIcons.KEYBOARD)&&!CpIcons.ICONS.containsKey("keyboard"),"icon set");
        // Arcs: a circle of radius 8 about 12,12 drawn as two arcs; sample every cubic.
        final List<float[]> cubics=new ArrayList<>();final float[] at=new float[2];
        CpSvgPath.parse("M12 4a8 8 0 1 0 0 16a8 8 0 1 0 0-16",new CpSvgPath.Builder(){
            public void moveTo(float x,float y){at[0]=x;at[1]=y;} public void lineTo(float x,float y){throw new AssertionError("line in a circle");}
            public void cubicTo(float x1,float y1,float x2,float y2,float x,float y){cubics.add(new float[]{at[0],at[1],x1,y1,x2,y2,x,y});at[0]=x;at[1]=y;}
            public void close(){}
        });
        need(cubics.size()==4,"two half circles, two cubics each: "+cubics.size());
        for(float[] c:cubics)for(int i=0;i<=10;i++){double t=i/10.0,u=1-t;
            double x=u*u*u*c[0]+3*u*u*t*c[2]+3*u*t*t*c[4]+t*t*t*c[6],y=u*u*u*c[1]+3*u*u*t*c[3]+3*u*t*t*c[5]+t*t*t*c[7];
            need(Math.abs(Math.hypot(x-12,y-12)-8)<.02,"on the circle: "+x+","+y);}
        need(Math.abs(cubics.get(3)[6]-12)<1e-4&&Math.abs(cubics.get(3)[7]-4)<1e-4,"ends where it started");
        // Relative and smooth commands, implicit lines after M, numbers without separators.
        final List<String> ops=new ArrayList<>();
        CpSvgPath.parse("m1 1 2 0l-.5.5h1v-1s1 1 2 2z",new CpSvgPath.Builder(){
            public void moveTo(float x,float y){ops.add("M"+x+","+y);} public void lineTo(float x,float y){ops.add("L"+x+","+y);}
            public void cubicTo(float x1,float y1,float x2,float y2,float x,float y){ops.add("C"+x1+","+y1+" "+x2+","+y2+" "+x+","+y);} public void close(){ops.add("Z");}
        });
        need(ops.equals(Arrays.asList("M1.0,1.0","L3.0,1.0","L2.5,1.5","L3.5,1.5","L3.5,0.5","C3.5,0.5 4.5,1.5 5.5,2.5","Z")),"path ops "+ops);
        try{CpSvgPath.parse("M1 1 Q",b);throw new AssertionError("truncated accepted");}catch(IllegalArgumentException expected){}
        System.out.println("svg ok");
    }

    /** The HUD draws every state without throwing (Android stand-ins draw nothing). */
    static void hud(){
        Clock clock=new Clock();Record sink=new Record();
        CpHudView view=new CpHudView(null);
        CpInput in=new CpInput(sink,view::invalidate,clock);in.configure(CpScheme.defaults());
        view.bind(in);view.onDraw(new android.graphics.Canvas());
        in.activate(true);view.onDraw(new android.graphics.Canvas());
        view.setState(CpHudState.parse("COHHUD 1\nseq 1\nui 0\nslot 0 1 300 1 Fire Blast\nslot 1 2 1000 4 Hasten\nslot 2 3 999 2 9mm Shot\nend\n".getBytes(StandardCharsets.UTF_8)));
        for(String trigger:new String[]{null,"L2","R2"}){
            if(trigger!=null)in.value(trigger,1f);
            view.onDraw(new android.graphics.Canvas());
        }
        in.value("L2",0f);in.value("R2",0f);
        in.value("DpadUp",1f);in.point(0f,-1f);view.onDraw(new android.graphics.Canvas());in.value("DpadUp",0f);
        in.pointerActivity();view.onDraw(new android.graphics.Canvas());
        in.value("DpadDown",1f);view.onDraw(new android.graphics.Canvas());in.value("DpadDown",0f);     // the Windows ring with the keyboard icon
        in.setMenus(true);view.onDraw(new android.graphics.Canvas());in.setMenus(false);
        CpScheme.Draft d=new CpScheme.Draft(CpScheme.defaults());d.swap=false;d.petals=false;d.scale=.6f;
        for(String b:CpScheme.BUTTONS)d.buttons.get(b).set(0,null);
        in.configure(d.build());view.onDraw(new android.graphics.Canvas());
        System.out.println("hud ok");
    }

    public static void main(String[] args)throws Exception{
        String only=args.length>0?args[0]:"";
        if(only.isEmpty()||only.equals("actions"))actions();
        if(only.isEmpty()||only.equals("scheme"))scheme();
        if(only.isEmpty()||only.equals("files"))files();
        if(only.isEmpty()||only.equals("bindfile"))bindFile();
        if(only.isEmpty()||only.equals("inputs"))inputs();
        if(only.isEmpty()||only.equals("rings"))rings();
        if(only.isEmpty()||only.equals("pointer"))pointer();
        if(only.isEmpty()||only.equals("bridge"))bridge();
        if(only.isEmpty()||only.equals("hudstate"))hudState();
        if(only.isEmpty()||only.equals("svg"))svg();
        if(only.isEmpty()||only.equals("hud"))hud();
        if(only.equals("bindtext"))System.out.print(CpBindFile.generate(CpScheme.defaults()).text());
    }
}'''


@unittest.skipUnless(shutil.which('javac') and shutil.which('java'), 'no JDK here')
class ConsolePortJava(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory(prefix='coh-consoleport-')
        work = Path(cls.directory.name)
        sources = []
        for name, text in STUBS.items():
            path = work / 'stubs' / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
            sources.append(str(path))
        harness = work / 'CpDesktopTest.java'
        harness.write_text(HARNESS)
        sources += [str(JAVA / n) for n in ('ControllerInput.java', 'ControllerBridge.java', 'ClientInput.java', 'ControllerProfile.java')]
        sources += [str(cp_source(n)) for n in CP_SOURCES]
        sources.append(str(JAVA / 'ControllerManager.java'))
        sources.append(str(harness))
        result = subprocess.run(['java', '-m', 'jdk.compiler/com.sun.tools.javac.Main', '--release', '8', '-encoding', 'UTF-8',
                                 '-Xlint:all', '-Xlint:-options', '-Werror', '-d', str(work / 'out'), *sources],
                                capture_output=True, text=True, timeout=300)
        if result.returncode:
            raise AssertionError(result.stdout + result.stderr)
        cls.classes = work / 'out'

    @classmethod
    def tearDownClass(cls):
        cls.directory.cleanup()

    def run_case(self, case):
        result = subprocess.run(['java', '-cp', str(self.classes), PACKAGE + '.CpDesktopTest', case],
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(case + ' ok', result.stdout)

    def test_action_catalog_ids_commands_and_names(self): self.run_case('actions')
    def test_scheme_defaults_round_trip_and_refusals(self): self.run_case('scheme')
    def test_scheme_file_is_atomic_and_bounded(self): self.run_case('files')
    def test_bind_file_pool_lines_and_nop_for_unused_chords(self): self.run_case('bindfile')
    def test_sets_chords_one_at_a_time_and_tap_timing(self): self.run_case('inputs')
    def test_rings_hold_point_release_tap_and_tap_mode(self): self.run_case('rings')
    def test_pointer_wake_and_dialogs_turn_a_into_click_and_b_into_escape(self): self.run_case('pointer')
    def test_chords_reach_the_bridge_modifier_first_with_upper_case_shift_letters(self): self.run_case('bridge')
    def test_hud_state_file_parse(self): self.run_case('hudstate')
    def test_icon_paths_and_arcs(self): self.run_case('svg')
    def test_hud_draws_every_state(self): self.run_case('hud')

    def test_the_default_bind_file_is_the_one_ci_loads_into_the_game(self):
        # CI's controller probe (armport/app/interactive_host.py) plays the app's part with this file:
        # it must be what the app writes for the default scheme.
        result = subprocess.run(['java', '-cp', str(self.classes), PACKAGE + '.CpDesktopTest', 'bindtext'],
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, (ROOT / 'armport/app/consoleport-default-keybinds.txt').read_text())


class ConsolePortMockup(unittest.TestCase):
    """The approved mockup (integrations/consoleport/reference) is the drawing's source of truth."""
    def mockup(self):
        return MOCKUP.read_text()

    def test_icons_are_the_mockups(self):
        text = self.mockup()
        block = text[text.index('const IC = {'):text.index('\n};', text.index('const IC = {'))]
        icons = dict(re.findall(r"^\s*(\w+): '([^']*)',?$", block, re.M))
        java = cp_source('CpIcons').read_text()
        ours = dict(re.findall(r'm\.put\("(\w+)","([^"]*)"\);', java))
        self.assertEqual(ours, icons)
        chev = dict(re.findall(r"(\w+): '([^']*)'", text[text.index('const CHEV = {'):text.index('};', text.index('const CHEV = {'))]))
        names = {'DUP': 'DpadUp', 'DDOWN': 'DpadDown', 'DLEFT': 'DpadLeft', 'DRIGHT': 'DpadRight'}
        self.assertEqual(dict(re.findall(r'c\.put\("(\w+)","([^"]*)"\);', java)), {names[k]: v for k, v in chev.items()})

    def test_cluster_and_small_icon_geometry_are_the_mockups(self):
        text = self.mockup()
        cl = re.findall(r"\['(\w+)', (\d+), (\d+), '([UDLR])'\]", text[text.index('const CL = '):text.index('\n', text.index('const CL = '))])
        names = {'DLEFT': 'DpadLeft', 'DUP': 'DpadUp', 'DRIGHT': 'DpadRight', 'DDOWN': 'DpadDown', 'LB': 'L1', 'RB': 'R1'}
        view = cp_source('CpHudView').read_text()
        ours = re.findall(r'\{"(\w+)",(\d+),(\d+),\'([UDLR])\'\}', view)
        self.assertEqual(ours, [(names.get(b, b), x, y, d) for b, x, y, d in cl])
        pet = text[text.index('const PET_OFF = '):text.index('\n', text.index('const PET_OFF = '))]
        for direction in 'DULR':
            theirs = re.search(direction + r': (\[\[.*?\]\])', pet).group(1).replace(' ', '')
            mine = re.search(r"PETALS\.put\('" + direction + r"',new int\[\]\[\]\{(.*?)\}\);", view).group(1)
            self.assertEqual(mine.replace('{', '[').replace('}', ']'), theirs[1:-1])
        self.assertIn('const LCOL = { \'\': \'#c9d1dc\', LT: \'#3bc9db\', RT: \'#ffa94d\', LTRT: \'#b197fc\' };', text)
        self.assertIn('SET_COLORS={0xffc9d1dc,0xff3bc9db,0xffffa94d,0xffb197fc}', view)


class ConsolePortWiring(unittest.TestCase):
    """The layer's wiring in the app, the guest and the client patch series."""
    def test_activity_builds_the_controller_after_the_manager_and_closes_it(self):
        activity = (JAVA / 'ClientActivity.java').read_text()
        create = activity.index('consolePort=new CpController(this,root,root.indexOfChild(cursor),controller,controllerOutput,getFilesDir(),consolePortHost());')
        self.assertLess(activity.index('controller=new ControllerManager('), create)
        self.assertLess(create, activity.index('consolePort.setEnabled(ClientRuntime.consolePortEnabled(this));'))
        self.assertIn('controllerOutput.refresh();refreshConsolePort();inputHandler.postDelayed(this,32);', activity)
        self.assertIn('if(consolePort!=null)consolePort.close();if(controller!=null)controller.close();super.onDestroy();', activity)
        tick = production_method(activity, 'private void refreshConsolePort(')
        self.assertIn('canSendPerformanceCommand()&&service.canSendGameCommand(ClientCommands.Command.LOAD_BINDS)', tick)
        self.assertIn('gameSessionRunning()&&inputActive&&!menuOpen&&hasWindowFocus(),world);', tick)
        # Without the game's state file the guest's word decides whether the hero is in the world.
        self.assertIn('boolean world=state!=null&&("connected".equals(state.sessionPhase)||"grounded".equals(state.sessionPhase));', tick)
        host = production_method(activity, 'private CpController.Host consolePortHost(')
        self.assertIn('service.requestGameCommand(ClientCommands.Command.LOAD_BINDS,null)', host)
        self.assertIn('@Override public void dialogOpened(){mappingsOpen=true;refreshControllerCapture();}', host)
        self.assertIn('ClientRuntime.setConsolePortEnabled(ClientActivity.this,enabled);', host)
        # The two methods compile against the activity members they use.
        source = HOST_ACTIVITY.replace('PRODUCTION_METHODS', tick + '\n' + host)
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            stubs = []
            for name, text in STUBS.items():
                path = work / 'stubs' / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text)
                stubs.append(str(path))
            (work / 'HostActivity.java').write_text(source)
            result = subprocess.run(['java', '-m', 'jdk.compiler/com.sun.tools.javac.Main', '--release', '8', '-encoding', 'UTF-8',
                                     '-d', str(work / 'out'), *stubs, *[str(JAVA / n) for n in ('ControllerInput.java', 'ControllerBridge.java',
                                     'ClientInput.java', 'ControllerProfile.java', 'ControllerManager.java', 'ClientCommands.java')],
                                     *[str(JAVA / (n + '.java')) for n in CP_SOURCES], str(work / 'HostActivity.java')],
                                    capture_output=True, text=True, timeout=300)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_manager_routes_buttons_and_the_ring_stick_only_while_on(self):
        manager = (JAVA / 'ControllerManager.java').read_text()
        self.assertIn('if(consolePort!=null&&CpInput.handles(source))consolePort.value(source,value);', manager)
        self.assertIn('else input.value(source,value);', manager)
        self.assertIn('feed(source,Math.max(digital.get(source),analog.getOrDefault(source,0f)));', manager)
        self.assertIn('analog.put(source,value);feed(source,Math.max(value,digital.getOrDefault(source,0f)));', manager)
        self.assertIn('boolean ring=consolePort!=null&&consolePort.point(rightX,rightY);', manager)
        self.assertIn('input.configure(consolePort!=null?CpInput.baseLayers(next.layers.get(0).bindings):next.layers,next.deadzone,next.sensitivity)', manager)
        self.assertIn('input.activate(active);if(consolePort!=null)consolePort.activate(active);', manager)

    def test_bind_load_is_allowed_by_both_lists_and_the_option_reaches_the_guest(self):
        commands = (JAVA / 'ClientCommands.java').read_text()
        self.assertIn('LOAD_BINDS("load_binds","/bind_load",false);', commands)
        self.assertIn('"/bind_load".equals(line)', (JAVA / 'InteractiveRfbClient.java').read_text())
        runtime = (JAVA / 'ClientRuntime.java').read_text()
        self.assertIn('"COH_CONSOLEPORT="+(consolePortEnabled(context)?"1":"0"),', runtime)
        self.assertIn('.getBoolean("consoleport-controller", false);', runtime)

    def test_the_keyboard_dialog_types_a_chat_line_only_with_a_hero_in_the_world(self):
        activity = (JAVA / 'ClientActivity.java').read_text()
        self.assertIn('else if("ChatEntry".equals(action))showChatInput();', activity)
        dialog = production_method(activity, 'private void showChatInput(')
        self.assertIn('if(!canSendPerformanceCommand()){showTextInput();return;}', dialog)
        self.assertIn('boolean queued=line?service.sendChatLine(targetSession,value):service.sendText(targetSession,value,false);', dialog)
        self.assertIn('if(!inputActive||service==null||!targetSession.equals(shownSession))return;', dialog)
        self.assertIn('dialog.setOnDismissListener(d->{textDialogVisible=false;activeTextDialog=null;', dialog)
        runtime = production_method((JAVA / 'ClientRuntime.java').read_text(), 'public synchronized boolean sendChatLine(')
        self.assertIn('if (!ClientInput.validChatLine(line) || !canSendPerformanceCommand()) return false;', runtime)
        self.assertIn('recordLifecycle("chat_line_dispatch characters=" + line.length());', runtime)      # the length, never the text
        transport = production_method((JAVA / 'InteractiveRfbClient.java').read_text(), 'public synchronized void sendChatLine(')
        self.assertIn('sendChatCommand(line, expectedEpoch);', transport)
        self.assertIn('if (line == null || line.length() > 64 || line.trim().isEmpty()) throw new IOException("Invalid chat line");', transport)
        self.assertIn('case "ChatEntry":return "Keyboard: chat line or /command";', (JAVA / 'ControllerDialog.java').read_text())

    def test_build_lists_every_consoleport_source(self):
        sys.path.insert(0, str(ROOT / 'armport/app'))
        import build_thor_apk
        for name in CP_SOURCES:
            self.assertIn('android/interactive/src/main/java/io/github/russianranger/cohclientinteractive/%s.java' % name,
                          build_thor_apk.ADDED_JAVA_SOURCES)

    def test_guest_links_the_binds_and_names_the_hud_file_only_when_asked(self):
        sys.path[:0] = [str(ROOT / 'armport/app'), str(ROOT / 'android/guest')]
        import armport_interactive as armport
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'work').mkdir()
            (root / 'socket').mkdir()
            client = armport.ArmPortClient.__new__(armport.ArmPortClient)
            client.armport_work = root / 'work'
            client.args = SimpleNamespace(socket_dir=root / 'socket')
            client.ctx = SimpleNamespace(report={})
            (root / 'socket' / armport.CONTROLLER_HUD_FILE).write_text('stale')
            old = os.environ.pop('COH_CONSOLEPORT', None)
            try:
                environment = client.controller_environment({})
                self.assertNotIn('ARMPORT_HUD_FILE', environment)
                link = root / 'work/keybinds.txt'
                self.assertTrue(link.is_symlink())
                self.assertEqual(os.readlink(link), str(root / 'socket' / 'consoleport-keybinds.txt'))
                self.assertEqual(client.ctx.report['controller_consoleport'],
                                 {'format': 1, 'binds_linked': True, 'hud_requested': False})
                # A file an earlier client left is removed whether or not this launch writes one.
                self.assertFalse((root / 'socket' / armport.CONTROLLER_HUD_FILE).exists())
                (root / 'socket' / armport.CONTROLLER_HUD_FILE).write_text('stale')
                os.environ['COH_CONSOLEPORT'] = '1'
                environment = client.controller_environment({})
                self.assertEqual(environment['ARMPORT_HUD_FILE'], 'Z:' + str(root / 'socket/consoleport-hud.txt').replace('/', '\\'))
                self.assertFalse((root / 'socket' / armport.CONTROLLER_HUD_FILE).exists())
                self.assertTrue(link.is_symlink())
                client.args = SimpleNamespace()
                environment = client.controller_environment({})
                self.assertEqual(client.ctx.report['controller_consoleport']['error_type'], 'FileNotFoundError')
                self.assertNotIn('ARMPORT_HUD_FILE', environment)
            finally:
                os.environ.pop('COH_CONSOLEPORT', None)
                if old is not None:
                    os.environ['COH_CONSOLEPORT'] = old
        source = (ROOT / 'armport/app/armport_interactive.py').read_text()
        self.assertIn('environment = self.controller_environment(environment)\n        environment = self.armport_gpu_environment(environment, label)', source)

    def test_client_patches_are_in_the_series_and_match_the_app(self):
        series = (ROOT / 'armport/patches/series').read_text().split()
        for name in ('0139-armport-interact-nearest.patch', '0140-armport-controller-hud-state.patch'):
            self.assertIn(name, series)
        self.assertLess(series.index('0139-armport-interact-nearest.patch'), series.index('0140-armport-controller-hud-state.patch'))
        interact = (ROOT / 'armport/patches/0139-armport-interact-nearest.patch').read_text()
        self.assertIn('{ 0, "interact_nearest", CMD_INTERACT_NEAREST, {{ 0 }}, 0,', interact)
        self.assertIn('interact_nearest', cp_source('CpAction').read_text())
        hud = (ROOT / 'armport/patches/0140-armport-controller-hud-state.patch').read_text()
        for marker in ('getenv("ARMPORT_HUD_FILE")', '"COHHUD 1\\nseq "', '"end\\n"', '"\\nui "', '"tray "', '"slot "',
                       '#if defined(__aarch64__) && defined(__MINGW32__)', 'MOVEFILE_REPLACE_EXISTING',
                       # 0.13.99: in the world or in a full-screen menu, and which hero; a fresh file every five seconds.
                       '"game "', 'in_game = e && e->pl && e->pchar && !shell_menu();', 'e && e->db_id > 0 ? e->db_id : 0',
                       '(DWORD)(now - armport_hud.last_write) >= 5000'):
            self.assertIn(marker, hud)
        # 0139 leaves the player's own pets out and prefers a contact to a passer-by.
        for marker in ('|| entIsMyPet( e ) )', 'e->contactOrPnpc', 'wanted > bestWanted || (wanted == bestWanted && distance < bestDistance)'):
            self.assertIn(marker, interact)
        controller = (JAVA / 'CpController.java').read_text()
        self.assertIn('STALE_MS=15000', controller)
        self.assertIn('System.currentTimeMillis()-modified>STALE_MS', controller)
        self.assertIn('boolean inGame=game.gameKnown?game.inGame:world;', controller)
        self.assertIn('input.setMenus(enabled&&!inGame);', controller)
        # The last hero named counts, so a stale state file during a zone load does not load the binds again.
        self.assertIn('String key=session+"/"+heroId;', controller)
        self.assertIn('if(next.gameKnown&&next.heroId>0)heroId=next.heroId;', controller)
        self.assertIn('seenSession=session;game=CpHudState.EMPTY;shownBytes=null;heroId=0;', controller)
        state = cp_source('CpHudState').read_text()
        self.assertIn('FLAG_ACTIVE=1,FLAG_AUTO=2,FLAG_LOW_ENDURANCE=4', state)
        self.assertIn('flags |= 1;', hud)
        self.assertIn('flags |= 2;', hud)
        self.assertIn('flags |= 4;', hud)


# The activity members the two extracted methods use, with ClientActivity's own signatures.
HOST_ACTIVITY = r'''
package io.github.russianranger.cohclientinteractive;
final class ClientRuntime {static void setConsolePortEnabled(Object context,boolean enabled){}}
final class ClientService {
    boolean canSendGameCommand(ClientCommands.Command command){return true;}
    boolean requestGameCommand(ClientCommands.Command command,String name){return true;}
}
class ClientActivity extends android.app.Activity {
    ClientService service;CpController consolePort;android.widget.CheckBox consolePortBox;
    String shownSession="";boolean inputActive,menuOpen,mappingsOpen;
    static final class State {String sessionPhase="menu";}
    State state;
    private boolean canSendPerformanceCommand(){return true;}
    private boolean gameSessionRunning(){return true;}
    public boolean hasWindowFocus(){return true;}
    private void releaseControls(boolean discardPending){}
    private void refreshMovementControls(){}
    private void refreshDeadlineControls(){}
    private void refreshControllerCapture(){}
    private void immersive(){}
    PRODUCTION_METHODS
}
'''


if __name__ == '__main__':
    unittest.main()
