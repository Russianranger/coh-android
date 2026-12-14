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

0.13.100 (owner, 2026-12-03, after 0.13.99 on the Thor: "I would like powers to maintain the
graphics you would see normally. I also need a way to alternate the cursor from a mouselook mode
and a free cursor mode ... the cursor needs to pin itself in the middle and hide itself while in
mouselook mode"): the game's own pictures on the HUD (client patch 0142, CpIconStore), and mouse
look on the right stick (client patch 0143, CpInput's look, CpLook).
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
CP_SOURCES = ('CpAction', 'CpBindFile', 'CpBindingsDialog', 'CpController', 'CpFollow', 'CpHeroSchemes', 'CpHudEditor', 'CpHudState', 'CpHudView', 'CpIcons',
              'CpIconStore', 'CpInput', 'CpLook', 'CpScheme', 'CpSvgPath', 'CpCompanionState')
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
    /** The last list a dialog was built with, so a test can choose from it as a finger would. */
    public static CharSequence[] lastItems;public static DialogInterface.OnClickListener lastListener;
    public static void choose(int which){DialogInterface.OnClickListener listener=lastListener;lastListener=null;listener.onClick(new AlertDialog(),which);}
    public static final int BUTTON_POSITIVE=-1,BUTTON_NEGATIVE=-2,BUTTON_NEUTRAL=-3;
    public void show(){} public void dismiss(){}
    public Button getButton(int which){return null;}
    public void setOnDismissListener(DialogInterface.OnDismissListener listener){}
    public static class Builder {
        public Builder(Context context){}
        public Builder setTitle(CharSequence title){return this;}
        public Builder setView(View view){return this;}
        public Builder setItems(CharSequence[] items,DialogInterface.OnClickListener listener){lastItems=items;lastListener=listener;return this;}
        public Builder setMessage(CharSequence message){return this;}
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
    'android/graphics/Bitmap.java': r'''package android.graphics;
public final class Bitmap {
    public enum Config {ALPHA_8,RGB_565,ARGB_8888}
    public final int width,height;public final int[] colors;
    private Bitmap(int[] colors,int width,int height){this.colors=colors.clone();this.width=width;this.height=height;}
    public static Bitmap createBitmap(int[] colors,int width,int height,Config config){
        if(colors.length<width*height||width<1||height<1||config!=Config.ARGB_8888)throw new IllegalArgumentException("bitmap");
        return new Bitmap(colors,width,height);
    }
}''',
    'android/graphics/Rect.java': r'''package android.graphics;
public final class Rect {public int left,top,right,bottom;}''',
    'android/graphics/Canvas.java': r'''package android.graphics;
public class Canvas {
    /** The stand-in draws nothing; it counts the pictures drawn so a test can see them go by. */
    public int bitmaps,clips;
    public boolean clipPath(Path path){clips++;return true;}
    public void drawBitmap(Bitmap bitmap,Rect src,RectF dst,Paint paint){if(bitmap==null||dst==null||dst.right<=dst.left)throw new IllegalArgumentException("drawBitmap");bitmaps++;}
    public int save(){return 1;} public void restore(){} public void translate(float dx,float dy){} public void scale(float sx,float sy){}
    public void drawCircle(float cx,float cy,float radius,Paint paint){} public void drawPath(Path path,Paint paint){}
    public void drawText(String text,float x,float y,Paint paint){} public void drawArc(RectF oval,float startAngle,float sweepAngle,boolean useCenter,Paint paint){}
    public void drawRoundRect(RectF rect,float rx,float ry,Paint paint){}
    public void drawRect(float left,float top,float right,float bottom,Paint paint){}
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
    public void setFilterBitmap(boolean filter){}
    public void setStrokeWidth(float w){} public void setTextAlign(Align a){} public Typeface setTypeface(Typeface t){return t;} public Shader setShader(Shader s){return s;}
    public PathEffect setPathEffect(PathEffect e){return e;} public void setTextSize(float s){size=s;} public float getTextSize(){return size;}
    public void setShadowLayer(float radius,float dx,float dy,int color){} public void clearShadowLayer(){} public float measureText(String text){return text.length()*size*.5f;}
}''',
    'android/graphics/Path.java': r'''package android.graphics;
public class Path {
    public enum Direction {CW,CCW}
    public void addCircle(float x,float y,float radius,Direction direction){}
    public void moveTo(float x,float y){} public void lineTo(float x,float y){}
    public void cubicTo(float x1,float y1,float x2,float y2,float x3,float y3){} public void close(){} public void reset(){}
    public void arcTo(RectF oval,float startAngle,float sweepAngle,boolean forceMoveTo){}
}''',
    'android/graphics/PathEffect.java': r'''package android.graphics;
public class PathEffect {}''',
    'android/graphics/RadialGradient.java': r'''package android.graphics;
public class RadialGradient extends Shader {public RadialGradient(float centerX,float centerY,float radius,int[] colors,float[] stops,Shader.TileMode tileMode){}}''',
    'android/graphics/RectF.java': r'''package android.graphics;
public class RectF {public float left,top,right,bottom;public void set(float l,float t,float r,float b){left=l;top=t;right=r;bottom=b;}
    public void inset(float dx,float dy){left+=dx;top+=dy;right-=dx;bottom-=dy;}}''',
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
    /** A touch for the HUD's arrange mode: the stand-in carries what the view reads. */
    public static final int ACTION_DOWN=0,ACTION_UP=1,ACTION_CANCEL=3;
    public int masked;public float x,y;
    public MotionEvent(){} public MotionEvent(int action,float x,float y){masked=action;this.x=x;this.y=y;}
    public int getActionMasked(){return masked;} public float getX(){return x;} public float getY(){return y;}
    public static final int ACTION_MOVE=2,AXIS_X=0,AXIS_Y=1,AXIS_Z=11,AXIS_RX=12,AXIS_RY=13,AXIS_RZ=14,AXIS_HAT_X=15,AXIS_HAT_Y=16,AXIS_LTRIGGER=17,AXIS_RTRIGGER=18,AXIS_GAS=22,AXIS_BRAKE=23;
    public int getAction(){return 0;} public float getAxisValue(int axis){return 0;} public int getSource(){return 0;}
}''',
    'android/view/Gravity.java': r'''package android.view;
public final class Gravity {public static final int TOP=48,CENTER_VERTICAL=16,CENTER_HORIZONTAL=1;}''',
    'android/view/ViewConfiguration.java': r'''package android.view;
public class ViewConfiguration {public static ViewConfiguration get(android.content.Context context){return new ViewConfiguration();} public int getScaledTouchSlop(){return 8;}}''',
    'android/view/View.java': r'''package android.view;
import android.content.Context;import android.graphics.Canvas;
public class View {
    public static final int VISIBLE=0,INVISIBLE=4,GONE=8,IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS=4;
    public interface OnClickListener {void onClick(View v);}
    private int visibility;private float alpha=1;private boolean clickable;private OnClickListener click;private final Context context;
    public View(Context context){this.context=context;}
    public Context getContext(){return context;} public boolean onTouchEvent(MotionEvent event){return false;} public boolean isClickable(){return clickable;}
    public void setBackgroundColor(int color){} public boolean performClick(){if(click!=null)click.onClick(this);return click!=null;}
    public void setWillNotDraw(boolean b){} public void setClickable(boolean b){clickable=b;} public void setFocusable(boolean b){} public void setImportantForAccessibility(int mode){}
    public void invalidate(){} public void postInvalidateOnAnimation(){} public final int getWidth(){return 1280;} public final int getHeight(){return 720;}
    protected void onDraw(Canvas canvas){} protected void onSizeChanged(int w,int h,int oldw,int oldh){}
    public void setVisibility(int v){visibility=v;} public int getVisibility(){return visibility;} public void setAlpha(float a){alpha=a;} public float getAlpha(){return alpha;}
    public void setOnClickListener(OnClickListener l){click=l;} public void setPadding(int l,int t,int r,int b){}
}''',
    'android/view/ViewGroup.java': r'''package android.view;
public abstract class ViewGroup extends View {
    public ViewGroup(android.content.Context c){super(c);}
    public static class LayoutParams {public static final int MATCH_PARENT=-1,WRAP_CONTENT=-2;public LayoutParams(int w,int h){}}
    public final java.util.List<View> children=new java.util.ArrayList<>();
    public void addView(View child){children.add(child);} public void addView(View child,int index,LayoutParams params){children.add(child);} public void addView(View child,LayoutParams params){children.add(child);}
    public void removeView(View child){children.remove(child);} public void removeAllViews(){children.clear();}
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
public class FrameLayout extends android.view.ViewGroup {public FrameLayout(android.content.Context c){super(c);} public static class LayoutParams extends android.view.ViewGroup.LayoutParams {public LayoutParams(int w,int h){super(w,h);} public LayoutParams(int w,int h,int gravity){super(w,h);}}}''',
    'android/widget/HorizontalScrollView.java': r'''package android.widget;
public class HorizontalScrollView extends FrameLayout {public HorizontalScrollView(android.content.Context c){super(c);}}''',
    'android/widget/LinearLayout.java': r'''package android.widget;
public class LinearLayout extends android.view.ViewGroup {public static final int HORIZONTAL=0,VERTICAL=1;public LinearLayout(android.content.Context c){super(c);} public void setOrientation(int o){} public void setGravity(int g){}}''',
    'android/widget/ScrollView.java': r'''package android.widget;
public class ScrollView extends FrameLayout {public ScrollView(android.content.Context c){super(c);}}''',
    'android/widget/Spinner.java': r'''package android.widget;
public class Spinner extends AdapterView<SpinnerAdapter> {public Spinner(android.content.Context c){super(c);} public void setAdapter(SpinnerAdapter a){}}''',
    'android/widget/SpinnerAdapter.java': r'''package android.widget;
public interface SpinnerAdapter {}''',
    'android/widget/TextView.java': r'''package android.widget;
public class TextView extends android.view.View {
    public TextView(android.content.Context c){super(c);}
    private CharSequence shown="";
    public final void setText(CharSequence t){shown=t;} public CharSequence getText(){return shown;} public void setAllCaps(boolean b){} public void setSingleLine(boolean b){} public void setHint(CharSequence h){}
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
        // 0.13.100: the right stick's switch is a NATIVE that CpInput keeps to itself; inspirations name what they use.
        need(CpAction.find("native:LookToggle").kind==CpAction.Kind.NATIVE&&CpAction.find("native:LookToggle").target.equals(CpAction.LOOK_TOGGLE)
            &&CpAction.find("native:LookToggle").icon.equals("look")&&!ControllerInput.ACTIONS.contains("LookToggle"),"look toggle");
        need("Respite".equals(CpAction.find("insp:Respite").inspirationName())&&CpAction.find("power:Fly").inspirationName()==null&&CpAction.find("insp:Luck").powerName()==null,"names by family");
        need(CpAction.find("interact").target.equals("interact_nearest")&&!CpAction.find("interact").needs.isEmpty(),"interact needs 0139");
        for(String bad:new String[]{null,"","x","power:","power: Fire","power:Fire ","power:Fire  Blast","power:Fire\"Blast","power:a$$b","power:Fire;Blast","insp:Lu\\ck","nope:1","window:nope"})
            need(CpAction.find(bad)==null,"refused id "+bad);
        need(CpAction.nameProblem("Dramatic Improvement")==null&&CpAction.nameProblem("Kheldian's Grace")==null&&CpAction.nameProblem(new String(new char[41]).replace('\0','a'))!=null,"names");
        Set<String> ids=new HashSet<>();
        for(CpAction a:CpAction.catalog()){need(ids.add(a.id),"duplicate "+a.id);need(CpAction.find(a.id)!=null,"catalog id "+a.id);
            if(a.kind==CpAction.Kind.COMMAND)need(CpBindFile.safeCommand(a.target),"safe "+a.target);
            if(a.hold)need(a.target.equals("+up"),"only jump holds: "+a.id);}
        // 4 rings, 30 tray slots, 42 built-ins (5 movement, 8 targeting, 10 windows, 8 pets, 11 natives), 8 small inspirations.
        need(CpAction.catalog().size()==84,"catalog size "+CpAction.catalog().size());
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
        // 0.13.100: mouse look. R3 switches the right stick's mode; the nearest enemy moved to LT + R3.
        need(d.look&&d.lookSpeed==180&&d.action("R3",0).equals("native:LookToggle")&&d.action("R3",1).equals("target_enemy_near")&&d.hasLookToggle(),"mouse look defaults");
        need(d.toJson().contains("\"opacity\": 0.9, \"look\": true, \"lookSpeed\": 180, \"x\": 0.0, \"y\": 0.0, \"theme\": \"auto\"}"),"mouse look settings are saved: "+d.toJson().substring(0,220));
        // 14.0.1: the HUD's place and colours. A 0.13.100 file has neither and keeps the defaults; the round trip keeps what was set.
        String placedText=", \"x\": 0.0, \"y\": 0.0, \"theme\": \"auto\"";
        CpScheme from100=CpScheme.parse(d.toJson().replace(placedText,""));
        need(from100.x==0f&&from100.y==0f&&from100.theme.equals("auto")&&from100.action("R3",0).equals("native:LookToggle")&&from100.lookSpeed==180,"a 0.13.100 scheme loads");
        CpScheme.Draft moved=new CpScheme.Draft(d);moved.place(-.25f,-.4f);moved.theme="villain";moved.opacity=.5f;
        CpScheme movedBack=CpScheme.parse(moved.build().toJson());
        need(movedBack.x==-.25f&&movedBack.y==-.4f&&movedBack.theme.equals("villain")&&movedBack.opacity==.5f,"place and colours round trip");
        moved.place(9f,3f);need(moved.x==CpScheme.MAX_SHIFT_X&&moved.y==0f,"a drag past the edge stops at it: "+moved.x+" "+moved.y);
        moved.place(-9f,-9f);need(moved.x==-CpScheme.MAX_SHIFT_X&&moved.y==-CpScheme.MAX_SHIFT_Y,"and at the other");
        moved.place(Float.NaN,0f);need(moved.x==-CpScheme.MAX_SHIFT_X,"not a number: nothing moves");
        for(String bad:new String[]{"\"x\": 0.75","\"y\": 0.1","\"y\": -0.9","\"theme\": \"gold\"","\"theme\": 3"}){
            final String text=d.toJson().replace(bad.startsWith("\"x")?"\"x\": 0.0":bad.startsWith("\"y")?"\"y\": 0.0":"\"theme\": \"auto\"",bad);
            refused(()->CpScheme.parse(text),"a scheme with "+bad);
        }
        refused(()->CpScheme.parse(d.toJson().replace(", \"theme\": \"auto\"","")),"x and y without the colours");
        // The arranger's drag: two blocks exchange what they do in one set; the other sets stay.
        CpScheme.Draft swapped=new CpScheme.Draft(d);swapped.swap("A",1,"Y",1);
        need(swapped.buttons.get("A").get(1).equals("slot:4")&&swapped.buttons.get("Y").get(1).equals("slot:1")&&swapped.buttons.get("A").get(0).equals("jump")&&swapped.buttons.get("A").get(2).equals("altslot:1"),"swap in LT");
        swapped.swap("A",1,"L3",2);need(swapped.buttons.get("A").get(1)==null&&swapped.buttons.get("L3").get(2).equals("slot:4"),"an empty block exchanges too");
        swapped.swap("A",7,"Y",1);swapped.swap("Nope",1,"Y",1);swapped.build();
        CpScheme.Draft slow=new CpScheme.Draft(d);slow.look=false;slow.lookSpeed=90;
        CpScheme slowBack=CpScheme.parse(slow.build().toJson());
        need(!slowBack.look&&slowBack.lookSpeed==90,"mouse look settings round trip");
        // A scheme saved by 0.13.99 has neither of the two settings and no switch: it loads with the defaults and gets the switch.
        String before=d.toJson().replace(", \"look\": true, \"lookSpeed\": 180"+placedText,"")
            .replace("\"R3\": [\"native:LookToggle\", \"target_enemy_near\", null, null]","\"R3\": [\"target_enemy_near\", null, null, null]");
        need(!before.contains("look")&&before.contains("\"R3\": [\"target_enemy_near\", null, null, null]"),"a 0.13.99 file: "+before.substring(0,200));
        CpScheme upgraded=CpScheme.parse(before);
        need(upgraded.look&&upgraded.lookSpeed==180&&upgraded.action("R3",0).equals("native:LookToggle")&&upgraded.action("R3",1).equals("target_enemy_near"),"a 0.13.99 scheme gets the switch on R3");
        CpScheme taken=CpScheme.parse(before.replace("\"R3\": [\"target_enemy_near\", null, null, null]","\"R3\": [\"target_enemy_near\", \"follow\", null, null]"));
        need(taken.action("R3",0).equals("native:LookToggle")&&taken.action("R3",1).equals("follow")&&taken.action("R3",2)==null,"LT + R3 in use: the nearest enemy gives way");
        CpScheme own=CpScheme.parse(before.replace("\"R3\": [\"target_enemy_near\", null, null, null]","\"R3\": [\"follow\", \"jump\", null, \"assist\"]"));
        need(own.action("R3",0).equals("follow")&&own.action("R3",2).equals("native:LookToggle")&&own.hasLookToggle(),"R3 rebound: the switch takes R3's first free set");
        CpScheme full=CpScheme.parse(before.replace("\"R3\": [\"target_enemy_near\", null, null, null]","\"R3\": [\"follow\", \"jump\", \"assist\", \"unselect\"]"));
        need(!full.hasLookToggle()&&full.action("R3",0).equals("follow"),"R3 full: left as it is");
        // A scheme saved by this version is taken as it is, switch or no switch.
        CpScheme.Draft none=new CpScheme.Draft(d);none.buttons.get("R3").set(0,"target_enemy_near");none.buttons.get("R3").set(1,null);
        need(!CpScheme.parse(none.build().toJson()).hasLookToggle(),"a saved scheme without the switch stays so");
        refused(()->CpScheme.parse(d.toJson().replace("\"lookSpeed\": 180","\"lookSpeed\": 30")),"look speed too low");
        refused(()->CpScheme.parse(d.toJson().replace("\"lookSpeed\": 180","\"lookSpeed\": 180.5")),"look speed not whole");
        refused(()->CpScheme.parse(d.toJson().replace(", \"lookSpeed\": 180","")),"one of the two settings");
        refused(()->CpScheme.parse(d.toJson().replace("\"look\": true","\"look\": 1")),"look not a boolean");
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
        // 0.13.100: two of the 72 chords are kept back for the stick's mouse look (function keys: they type nothing).
        need(pool.size()==70&&new HashSet<>(pool).size()==70&&CpBindFile.CHORDS.size()==72&&new HashSet<>(CpBindFile.CHORDS).size()==72,"pool of 70 out of 72 chords");
        need(CpBindFile.LOOK_ON.equals("ControlLeft+F11")&&CpBindFile.LOOK_OFF.equals("ControlLeft+F12")&&!pool.contains(CpBindFile.LOOK_ON)&&!pool.contains(CpBindFile.LOOK_OFF)
            &&CpBindFile.CHORDS.indexOf(CpBindFile.LOOK_ON)==10&&CpBindFile.CHORDS.indexOf(CpBindFile.LOOK_OFF)==11&&CpBindFile.CHORDS.containsAll(pool),"the look chords");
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
        need(nops==70-r.chords.size(),"unused chords bind nop");
        need(r.lines.get(10).equals("CTRL+F11 \"stick_look 180\"")&&r.lines.get(11).equals("CTRL+F12 \"stick_look 0\"")&&!r.chords.containsValue(CpBindFile.LOOK_ON)&&!r.chords.containsValue(CpBindFile.LOOK_OFF),"the look lines: "+r.lines.subList(10,12));
        CpScheme.Draft quick=new CpScheme.Draft(CpScheme.defaults());quick.lookSpeed=300;
        need(CpBindFile.generate(quick.build()).lines.get(10).equals("CTRL+F11 \"stick_look 300\""),"the scheme's turning speed is in the bind");
        // 68 commands in the default scheme: two chords spare.
        need(r.chords.size()==68,"default commands "+r.chords.size());
        String text=r.text();
        need(text.endsWith("\n")&&!text.contains("\n\n")&&!text.contains("#")&&text.equals(new String(r.bytes(),StandardCharsets.US_ASCII)),"no blank or comment lines");
        need(text.contains("CTRL+F1 \"+up\"\n")&&text.contains("\"powexec_slot 1\"")&&text.contains("\"toggle powerlist\"")&&text.contains("\"interact_nearest\""),"commands present");
        CpScheme.Draft many=new CpScheme.Draft(CpScheme.defaults());int n=0;
        for(String b:CpScheme.BUTTONS)for(int set=0;set<4;set++)many.buttons.get(b).set(set,"power:Power "+(char)('A'+n/26)+(char)('A'+n++%26));
        CpBindFile.Result over=CpBindFile.generate(many.build());
        need(!over.unassigned.isEmpty()&&over.lines.size()==73&&over.chords.size()==70&&over.lines.get(10).startsWith("CTRL+F11 \"stick_look "),"too many commands: the pool is used, the rest is reported, the look chords stay");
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
        in.value("R2",1f);press(in,"L1");need(sink.take().isEmpty()&&in.hint().contains("LT + RT + LB"),"unbound hint: "+in.hint());release(in,"L1");
        in.value("L2",0f);in.value("R2",0f);clock.t+=CpInput.HINT_MS;in.tick();need(in.hint().isEmpty(),"hint expires");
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
        // 14.0.1 (client patch 0144): the hero whose binds the game loaded itself, the hero's side, and the hero's powers in the file's order.
        need(s.bindsHero==0&&!s.sideKnown&&s.powers().isEmpty(),"a client before patch 0144 says none of it");
        CpHudState entered=CpHudState.parse("COHHUD 1\nseq 3\ngame 1 12\nui 0\nlook 1\nbinds 12\nside 1\npower fly_fly Fly\npower sprint_sprint Sprint\npower fly_fly fly\ninsp heal_1 Respite\nend\n".getBytes(StandardCharsets.UTF_8));
        need(entered.bindsHero==12&&entered.heroId==12&&entered.sideKnown&&entered.side==1&&entered.look,"binds and side");
        need(entered.powers().size()==2&&entered.powers().get(0)[0].equals("Fly")&&entered.powers().get(0)[1].equals("fly_fly")&&entered.powers().get(1)[0].equals("Sprint"),"powers once each, in order");
        CpHudState list=CpHudState.parse("COHHUD 1\nseq 4\ngame 0 12\nui 0\nbinds 12\nside 1\nend\n".getBytes(StandardCharsets.UTF_8));
        need(list.bindsHero==12&&!list.sideKnown,"at the character list the side is not this hero's");
        for(String odd:new String[]{"side 3","side x","side 1 2","binds -4"}){
            CpHudState other=CpHudState.parse(("COHHUD 1\nseq 5\ngame 1 12\nui 0\n"+odd+"\nend\n").getBytes(StandardCharsets.UTF_8));
            need(other!=null&&!other.sideKnown&&other.bindsHero==0,"ignored: "+odd);
        }
        need(CpHudState.parse("COHHUD 1\nseq 5\nbinds x\nend\n".getBytes(StandardCharsets.UTF_8))==null,"a binds line that is not a number refuses the file");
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
        // 0.13.100: the look line, and the pictures (slots, the hero's powers, the inspirations carried).
        need(!s.lookKnown&&!s.look&&s.icon(0,3)==null&&s.iconKeys().isEmpty()&&s.icon(CpAction.find("slot:3"))==null,"an earlier client: no look line, no pictures");
        String rich="COHHUD 1\nseq 4\ngame 1 7\nui 0\nlook 1\ntray 0 1\nslot 0 3 640 1 Fire Blast\nicon 0 3 fireblast_fireblast\nslot 0 4 1000 0 Attack\nicon 0 4 macro_button_01\n"
            +"slot 1 2 1000 0 Hasten\nicon 1 9 speed_hasten\nicon 0 5 not-a-slot\nicon 0 3 Bad.Key\npower flight_fly Fly\npower speed_hasten Hasten\ninsp insp_heal_1 Respite\npower BAD Brawl\npower fitness_swift \nend\n";
        CpHudState r=CpHudState.parse(rich.getBytes(StandardCharsets.UTF_8));
        need(r.lookKnown&&r.look,"look on");
        need("fireblast_fireblast".equals(r.icon(0,3))&&"macro_button_01".equals(r.icon(0,4))&&"Attack".equals(r.name(0,4)),"slot pictures, a macro too");
        need(r.icon(1,9)==null&&r.icon(0,5)==null&&r.icon(1,2)==null,"a picture only for a listed slot");
        need("fireblast_fireblast".equals(r.icon(CpAction.find("slot:3")))&&"fireblast_fireblast".equals(r.icon(CpAction.find("power:fire blast"))),"a slot's picture, and by name through the tray");
        need("flight_fly".equals(r.icon(CpAction.find("power:Fly")))&&"speed_hasten".equals(r.icon(CpAction.find("power:Hasten")))&&"insp_heal_1".equals(r.icon(CpAction.find("insp:respite"))),"by name from the hero's lists");
        need(r.icon(CpAction.find("power:Brawl"))==null&&r.icon(CpAction.find("insp:Luck"))==null&&r.icon(CpAction.find("jump"))==null&&r.icon((CpAction)null)==null,"no picture: the app's icon");
        need(r.iconKeys().equals(new LinkedHashSet<>(Arrays.asList("fireblast_fireblast","macro_button_01","flight_fly","speed_hasten","insp_heal_1"))),"keys: "+r.iconKeys());
        need(!CpHudState.parse(rich.replace("look 1","look 0").getBytes(StandardCharsets.UTF_8)).look&&!CpHudState.parse(rich.replace("look 1","look 2").getBytes(StandardCharsets.UTF_8)).lookKnown,"look off; a malformed look line is ignored");
        need(!CpHudState.parse(rich.replace("game 1 7","game 0 7").getBytes(StandardCharsets.UTF_8)).look,"no look in a menu");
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
        // 0.13.100: the game's pictures. Slot 1 of the first tray (LT + A) and Sprint in the travel ring have one.
        in.configure(CpScheme.defaults());
        android.graphics.Canvas plain=new android.graphics.Canvas();view.onDraw(plain);
        need(plain.bitmaps==0&&view.pictureCount()==0,"no pictures yet");
        view.setState(CpHudState.parse("COHHUD 1\nseq 2\ngame 1 3\nui 0\nlook 1\nslot 0 1 300 1 Fire Blast\nicon 0 1 fire_blast\nslot 1 2 1000 4 Hasten\nicon 1 2 speed_hasten\npower sprint_sprint Sprint\nend\n".getBytes(StandardCharsets.UTF_8)));
        android.graphics.Canvas named=new android.graphics.Canvas();view.onDraw(named);
        need(named.bitmaps==0,"named in the state but not read yet: the initials stay");
        int[] pixels=new int[32*32];Arrays.fill(pixels,0xff336699);
        view.setPicture("fire_blast",new CpIconStore.Icon(32,32,pixels));view.setPicture("sprint_sprint",new CpIconStore.Icon(32,32,pixels));
        need(view.hasPicture("fire_blast")&&!view.hasPicture("speed_hasten")&&view.pictureCount()==2,"pictures kept by key");
        android.graphics.Canvas idle=new android.graphics.Canvas();view.onDraw(idle);
        need(idle.bitmaps==1&&idle.clips==1,"no trigger: the small LT icon of A shows the picture: "+idle.bitmaps);
        in.value("L2",1f);android.graphics.Canvas lt=new android.graphics.Canvas();view.onDraw(lt);in.value("L2",0f);
        need(lt.bitmaps==2,"LT held: the big icon and the small one: "+lt.bitmaps);
        in.value("DpadUp",1f);android.graphics.Canvas ring=new android.graphics.Canvas();view.onDraw(ring);in.value("DpadUp",0f);
        need(ring.bitmaps==2,"the travel ring shows Sprint's picture (and A's small icon): "+ring.bitmaps);
        view.clearPictures();android.graphics.Canvas cleared=new android.graphics.Canvas();view.onDraw(cleared);
        need(cleared.bitmaps==0&&view.pictureCount()==0,"another session: no pictures");
        System.out.println("hud ok");
    }

    /** A CpInput.Look that records what the game view is told. */
    static final class Aim implements CpInput.Look {
        final List<String> out=new ArrayList<>();float x,y;int beat,aims;
        public void parked(boolean parked){out.add(parked?"park":"free");}
        public void aim(float ax,float ay,int b){x=ax;y=ay;beat=b;aims++;}
        List<String> take(){List<String> copy=new ArrayList<>(out);out.clear();return copy;}
    }
    static final List<String> LOOK_ON_DOWN=Arrays.asList("ControlLeft+","F11+"),LOOK_ON_UP=Arrays.asList("F11-","ControlLeft-"),
            LOOK_OFF_DOWN=Arrays.asList("ControlLeft+","F12+"),LOOK_OFF_UP=Arrays.asList("F12-","ControlLeft-");
    /** One tick later the tap is up again. */
    static void tapUp(CpInput in,Clock clock,Record sink,List<String> up,String why){clock.t+=CpInput.TAP_MS;in.tick();need(sink.take().equals(up),why);}

    /** 14.0.1 (client patch 0144): the game starts the look itself when the hero enters; this class takes it over. */
    static void entryLook(){
        Record sink=new Record();Clock clock=new Clock();CpInput in=input(sink,clock);Aim aim=new Aim();in.setLook(aim);
        // The state says the look is on and the hero's binds were loaded by the game: ready and reported in one refresh.
        in.setLookReady(true);in.setLookReport(true,true);in.tick();
        need(sink.take().isEmpty(),"no chord: the look is already on");
        need(aim.take().equals(Collections.singletonList("park"))&&in.lookParked()&&aim.aims==1,"the pointer parks and the beat starts");
        in.look(1f,0f,.18f);clock.t+=16;in.tick();need(aim.x>.9f&&sink.take().isEmpty(),"the stick turns at once");
        int beats=aim.aims;clock.t+=CpInput.LOOK_BEAT_MS+CpInput.LOOK_BEAT_VARY_MS;in.tick();need(aim.aims==beats+1,"the beat goes on");
        // R3: the off chord, as for a look this class asked for.
        in.look(0f,0f,.18f);in.value("R3",1f);in.value("R3",0f);in.tick();
        need(sink.take().equals(LOOK_OFF_DOWN)&&!in.lookMode(),"the switch ends it");
        tapUp(in,clock,sink,LOOK_OFF_UP,"a tap");
        // A look the game started while this class does not want one (a dialog is up): the off chord, and no beat.
        Record sink2=new Record();Clock clock2=new Clock();CpInput in2=input(sink2,clock2);Aim aim2=new Aim();in2.setLook(aim2);
        in2.setDialogOpen(true);in2.setLookReady(true);in2.setLookReport(true,true);in2.tick();
        need(sink2.take().equals(LOOK_OFF_DOWN),"unwanted: the off chord");
        need(aim2.take().equals(Collections.singletonList("park"))&&aim2.aims==0,"the pointer is held at the middle while the game still reports the look, without a beat");
        tapUp(in2,clock2,sink2,LOOK_OFF_UP,"a tap");
        int silent=aim2.aims;clock2.t+=CpInput.LOOK_BEAT_MS*4;in2.tick();clock2.t+=CpInput.LOOK_BEAT_MS*4;in2.tick();
        need(aim2.aims==silent,"no beat for a look that is not wanted: the game ends it by itself even if the chord was not taken");
        in2.setLookReport(true,false);clock2.t+=CpInput.LOOK_SETTLE_MS+1;in2.tick();
        need(aim2.take().equals(Collections.singletonList("free"))&&!in2.lookParked(),"reported off: the cursor is free for the dialog");
        // The mode is the free cursor from the start (the scheme's setting): a look the game reports is ended the same way.
        CpScheme.Draft free=new CpScheme.Draft(CpScheme.defaults());free.look=false;
        Record sink3=new Record();Clock clock3=new Clock();CpInput in3=new CpInput(sink3,()->{},clock3);in3.configure(free.build());in3.activate(true);
        in3.setLookReady(true);in3.setLookReport(true,true);in3.tick();
        need(sink3.take().equals(LOOK_OFF_DOWN),"free cursor mode: off");
        System.out.println("entrylook ok");
    }

    /**
     * 14.0.3 (owner, 2026-12-08, after Save in the arranger: "the controls mess up, the mouse doesnt engage mouse
     * look, the chat box continuously gets typed into, its like thw controls shift"): the chords of a changed
     * layout wait for the game's word that it has that layout's bind file, and rest while its chat line is open.
     */
    static void follow(){
        // The sum the game makes of the file (client patch 0146): FNV-1a, never 0.
        need(CpBindFile.hash("a".getBytes(StandardCharsets.US_ASCII))==0xe40c292c&&CpBindFile.hash("foobar".getBytes(StandardCharsets.US_ASCII))==0xbf9cf968,"FNV-1a");
        need(CpBindFile.hash(new byte[0])==0x811c9dc5&&CpBindFile.hash(new byte[]{(byte)0xff})!=0,"empty and high bytes");
        CpScheme first=CpScheme.defaults();
        CpScheme.Draft d=new CpScheme.Draft(first);d.swap("A",0,"B",0);CpScheme swapped=d.build();
        CpBindFile.Result a=CpBindFile.generate(first),b=CpBindFile.generate(swapped);
        need(a.hash()==CpBindFile.hash(a.bytes())&&a.hash()!=b.hash(),"another layout is another file");
        // What went wrong: exchanging two blocks moves their commands to each other's chords.
        need(a.chordFor("jump").equals(b.chordFor("unselect"))&&a.chordFor("unselect").equals(b.chordFor("jump")),"the chords follow the layout's order");
        // The state's two lines.
        String text="COHHUD 1\nseq 3\ngame 1 12\nui 0\nlook 0\nbinds 12\nside 0\nbindsfile "+String.format("%08x",a.hash())+"\nchat 1\nend\n";
        CpHudState s=CpHudState.parse(text.getBytes(StandardCharsets.UTF_8));
        need(s.bindsFileKnown&&s.bindsFile==a.hash()&&s.chat&&s.bindsHero==12,"bindsfile and chat");
        CpHudState none=CpHudState.parse(text.replace("bindsfile "+String.format("%08x",a.hash()),"bindsfile 00000000").replace("chat 1","chat 0").getBytes(StandardCharsets.UTF_8));
        need(none.bindsFileKnown&&none.bindsFile==0&&!none.chat,"no file yet");
        CpHudState old=CpHudState.parse("COHHUD 1\nseq 3\ngame 1 12\nui 0\nbinds 12\nend\n".getBytes(StandardCharsets.UTF_8));
        need(!old.bindsFileKnown&&!old.chat,"a client before patch 0146 says neither");
        need(!CpHudState.parse(text.replace("bindsfile "+String.format("%08x",a.hash()),"bindsfile 12AB").getBytes(StandardCharsets.UTF_8)).bindsFileKnown,"eight lower-case hex digits");
        need(!CpHudState.parse(text.replace("game 1 12","game 0 12").getBytes(StandardCharsets.UTF_8)).chat,"no chat line outside the world");
        need(!CpHudState.EMPTY.bindsFileKnown&&!CpHudState.EMPTY.chat,"nothing known without a file");

        // CpFollow: the game's word decides once it names a loaded file for this hero.
        CpFollow f=new CpFollow();
        f.step(false,"s/12",0,a.hash(),true,1000);need(!f.follows&&!f.matched&&!f.rewrite&&!f.gaveUpNow,"a game that does not say: the old way");
        f.step(true,"s/12",a.hash(),a.hash(),true,1100);need(f.follows&&f.matched,"the game has this scheme's file");
        // Save: the scheme's file is another one until the game has read it.
        f.step(true,"s/12",a.hash(),b.hash(),true,2000);need(f.follows&&!f.matched&&!f.rewrite&&!f.gaveUpNow,"saved: wait");
        f.step(true,"s/12",a.hash(),b.hash(),true,2400);need(f.follows&&!f.matched,"still waiting");
        f.step(true,"s/12",b.hash(),b.hash(),true,2600);need(f.follows&&f.matched,"the game read the new file");
        // A game that does not follow: the file is written again, then the wait ends for this hero only, once.
        f.step(true,"s/12",b.hash(),a.hash(),true,10000);
        f.step(true,"s/12",b.hash(),a.hash(),true,10000+CpFollow.REWRITE_MS-1);need(!f.rewrite,"not yet");
        f.step(true,"s/12",b.hash(),a.hash(),true,10000+CpFollow.REWRITE_MS);need(f.rewrite&&f.follows,"written again");
        f.step(true,"s/12",b.hash(),a.hash(),true,10000+CpFollow.REWRITE_MS+16);need(!f.rewrite,"once per period");
        f.step(true,"s/12",b.hash(),a.hash(),true,10000+CpFollow.GIVE_UP_MS);need(f.gaveUpNow&&!f.follows&&!f.matched&&!f.rewrite,"given up");
        f.step(true,"s/12",b.hash(),a.hash(),true,10000+CpFollow.GIVE_UP_MS+16);need(!f.gaveUpNow&&!f.follows,"stays given up, said once");
        f.step(true,"s/13",b.hash(),a.hash(),true,30000);need(f.follows&&!f.matched,"another hero: the game's word again");
        // The menu is open (the state is not read): the wait does not count.
        CpFollow g=new CpFollow();
        g.step(true,"s/12",1,2,true,1000);g.step(true,"s/12",1,2,false,1000+CpFollow.GIVE_UP_MS*2);need(g.follows&&!g.gaveUpNow,"no count while the state is not read");
        g.step(true,"s/12",1,2,true,1000+CpFollow.GIVE_UP_MS*2+16);g.step(true,"s/12",1,2,true,1000+CpFollow.GIVE_UP_MS*2+32);need(g.follows&&!g.gaveUpNow,"counted from when it is read again");
        g.step(true,"s/12",1,2,true,1000+CpFollow.GIVE_UP_MS*3+16);need(g.gaveUpNow,"then given up");
        g.reset();g.step(true,"s/12",1,2,true,1);need(g.follows,"another session: nothing given up");

        // CpInput: a command sends nothing until the game has the file; natives and the look-off chord are not held back.
        Record sink=new Record();Clock clock=new Clock();CpInput in=input(sink,clock);
        need(in.bindsReady(),"ready unless told otherwise (a game that does not say)");
        in.setBindsReady(false);
        press(in,"A");need(sink.take().isEmpty()&&in.hint().equals("The game is loading this layout"),"jump waits: "+in.hint());release(in,"A");
        press(in,"DpadUp");need(in.ring()==null&&sink.take().isEmpty(),"a ring waits too");release(in,"DpadUp");
        press(in,"Start");need(sink.take().equals(Collections.singletonList("ClientMenu+")),"the menu never waits");release(in,"Start");
        in.setBindsReady(true);
        press(in,"A");need(sink.take().equals(Arrays.asList("ControlLeft+","F1+")),"ready: jump");release(in,"A");clock.t+=CpInput.TAP_MS;in.tick();
        need(sink.take().equals(Arrays.asList("F1-","ControlLeft-")),"jump up");
        // The chat line is open: no chord (its letters would be typed), no look; B empties and leaves the line.
        Aim aim=new Aim();in.setLook(aim);
        in.setChatOpen(true);in.setLookReady(true);in.tick();
        need(sink.take().isEmpty()&&aim.take().isEmpty()&&!in.lookParked(),"no look while the chat line is open");
        press(in,"X");need(sink.take().isEmpty()&&in.hint().equals("The chat line is open: B closes it"),"interact rests: "+in.hint());release(in,"X");
        in.value("L2",1f);press(in,"A");need(sink.take().isEmpty(),"a tray slot rests");release(in,"A");
        press(in,"B");need(sink.take().isEmpty(),"LT + B is not the closing B");release(in,"B");in.value("L2",0f);
        press(in,"B");List<String> closing=sink.take();need(closing.equals(Collections.singletonList("Escape+")),"B: Escape empties the line: "+closing);release(in,"B");
        clock.t+=CpInput.TAP_MS;in.tick();need(sink.take().equals(Collections.singletonList("Escape-")),"Escape up");
        clock.t+=CpInput.CHAT_ENTER_MS-CpInput.TAP_MS-1;in.tick();need(sink.take().isEmpty(),"not before CHAT_ENTER_MS");
        clock.t+=1;in.tick();need(sink.take().equals(Collections.singletonList("Enter+")),"still open: Enter leaves the empty line");
        clock.t+=CpInput.TAP_MS;in.tick();need(sink.take().equals(Collections.singletonList("Enter-")),"Enter up");
        // The game closed the line on Escape already: no Enter (it would open the line again).
        press(in,"B");release(in,"B");sink.take();in.setChatOpen(false);in.setLookReady(false);
        clock.t+=CpInput.CHAT_ENTER_MS;in.tick();need(sink.take().equals(Collections.singletonList("Escape-")),"closed meanwhile: no Enter");
        press(in,"X");String[] interact=in.binds().chordFor("interact").split("\\+");
        need(sink.take().equals(Arrays.asList(interact[0]+"+",interact[1]+"+")),"the line is closed: commands again");
        System.out.println("follow ok");
    }

    /** 14.0.4 (owner, 2026-12-08: "There should be a way to change the powers to drag and drop based on power set"). */
    static void powerSets(){
        String text="COHHUD 1\nseq 3\ngame 1 12\nui 0\n"
            +"pset Archery\npower archery_snapshot Snap Shot\npower archery_aimedshot Aimed Shot\npower archery_fistfulofarrows Fistful of Arrows\n"
            +"pset Veteran Rewards\npower temporary_sands Sands of Mu\n"
            +"pset Archery\npower archery_blazingarrow Blazing Arrow\n"
            +"pset \npower inherent_rest Rest\ninsp insp_respite Respite\nend\n";
        CpHudState s=CpHudState.parse(text.getBytes(StandardCharsets.UTF_8));
        need(s.powers().size()==6&&s.powers().get(0).length==3&&s.powers().get(0)[2].equals("Archery")&&s.powers().get(3)[2].equals("Veteran Rewards"),"each power carries its set");
        need(s.powerSets().equals(Arrays.asList("Archery","Veteran Rewards","")),"sets in the game's order, each once: "+s.powerSets());
        need(s.powersOf("Archery").size()==4&&s.powersOf("Archery").get(3)[0].equals("Blazing Arrow")&&s.powersOf("Nothing").isEmpty(),"a set's powers, also when its lines are apart");
        // Rows of the arranger: one set a row, a long set over several.
        List<List<String[]>> rows=s.powerRows(3);
        need(rows.size()==4&&rows.get(0).size()==3&&rows.get(1).size()==1&&rows.get(1).get(0)[0].equals("Blazing Arrow")
            &&rows.get(2).get(0)[2].equals("Veteran Rewards")&&rows.get(3).get(0)[0].equals("Rest"),"rows by set");
        for(List<String[]> row:rows)for(String[] power:row)need(power[2].equals(row.get(0)[2]),"one set in a row");
        need(s.powerRowOf("Veteran Rewards",3)==2&&s.powerRowOf("Archery",3)==0&&s.powerRowOf("Nothing",3)==0&&s.powerRows(0).size()==6,"the row a set starts at");
        // A game that does not name sets (before client patch 0149): one unnamed set, the old row.
        CpHudState old=CpHudState.parse("COHHUD 1\nseq 3\ngame 1 12\nui 0\npower archery_snapshot Snap Shot\npower archery_aimedshot Aimed Shot\nend\n".getBytes(StandardCharsets.UTF_8));
        need(old.powerSets().equals(Collections.singletonList(""))&&old.powerRows(8).size()==1&&old.powerRows(8).get(0).size()==2,"no set lines: one row");
        need(CpHudState.EMPTY.powerSets().isEmpty()&&CpHudState.EMPTY.powerRows(8).isEmpty(),"no powers: no rows");
        System.out.println("powersets ok");
    }

    /** 14.0.5: a layout for each hero, and the arranger's pages of up to three rows of powers. */
    static void heroLayouts()throws IOException{
        File dir=java.nio.file.Files.createTempDirectory("cp-heroes").toFile();
        CpHeroSchemes store=new CpHeroSchemes(dir);
        // Nothing saved: the built-in layout for everyone, nobody's own.
        CpHeroSchemes.Loaded none=store.load(3);
        need(!none.own&&none.problem.isEmpty()&&none.scheme.toJson().equals(CpScheme.defaults().toJson())&&store.others(3).size()==1&&store.others(0).isEmpty(),"nothing saved");
        // The layout saved before 14.0.5 is the default one: every hero starts from it.
        CpScheme.Draft d=new CpScheme.Draft(CpScheme.defaults());d.buttons.get("A").set(0,"autorun");CpScheme common=d.build();
        store.save(0,null,common);
        need(new File(dir,"consoleport.json").isFile()&&!store.hasOwn(3)&&store.load(3).scheme.toJson().equals(common.toJson())&&!store.load(3).own,"the default layout");
        // A layout saved with hero 3 in the world is that hero's; hero 4 and the default are as they were.
        d.buttons.get("A").set(0,"follow");CpScheme third=d.build();
        store.save(3,"Prima",third);
        need(new File(dir,"consoleport-hero-3.json").isFile()&&store.hasOwn(3)&&store.load(3).own&&store.load(3).scheme.toJson().equals(third.toJson()),"hero 3's own");
        need(store.load(4).scheme.toJson().equals(common.toJson())&&!store.load(4).own&&store.load(0).scheme.toJson().equals(common.toJson()),"the others keep the default");
        d.buttons.get("A").set(0,"jump");d.opacity=.6f;store.save(4,"Ralakar",d.build());
        need(store.load(3).scheme.toJson().equals(third.toJson())&&Math.abs(store.load(4).scheme.opacity-.6f)<1e-4,"each hero its own");
        // What can be copied: the default, then the other heroes by id, with the names the app knew.
        List<CpHeroSchemes.Entry> from3=store.others(3),from0=store.others(0);
        need(from3.size()==2&&from3.get(0).hero==0&&from3.get(0).label.equals("The default layout")&&from3.get(1).hero==4&&from3.get(1).label.equals("Ralakar"),"copies for hero 3");
        need(from0.size()==2&&from0.get(0).hero==3&&from0.get(0).label.equals("Prima")&&from0.get(1).hero==4,"copies for the default");
        need("Prima".equals(store.name(3))&&store.name(9)==null,"names");
        store.save(9,null,third);need(store.others(3).get(2).label.equals("Hero 9"),"a hero without a known name");
        store.remember(3,"Prima Two");need("Prima Two".equals(new CpHeroSchemes(dir).name(3))&&"Ralakar".equals(store.name(4)),"a name is replaced, the others stay");
        // Files that are not a hero's layout are not listed.
        new File(dir,"consoleport-hero-x.json").createNewFile();new File(dir,"consoleport-hero-05.json").createNewFile();new File(dir,"consoleport-hero-0.json").createNewFile();
        need(store.others(3).size()==3,"only whole ids: "+store.others(3).size());
        // A file that cannot be read: the default is used, the reason is told, the file stays.
        try(FileOutputStream out=new FileOutputStream(new File(dir,"consoleport-hero-4.json"))){out.write("{".getBytes(StandardCharsets.UTF_8));}
        CpHeroSchemes.Loaded broken=store.load(4);
        need(!broken.own&&broken.problem.startsWith("This hero's saved controller layout could not be loaded")&&broken.scheme.toJson().equals(common.toJson())&&new File(dir,"consoleport-hero-4.json").isFile(),"a refused file");
        // The hero uses the default again.
        store.forget(3);need(!store.hasOwn(3)&&store.load(3).scheme.toJson().equals(common.toJson()),"forgotten");

        // Pages of up to three rows; a row is one set.
        StringBuilder text=new StringBuilder("COHHUD 1\nseq 4\ngame 1 12\nui 0\n");
        String[] sets={"Archery","Devices","Fitness","Flight","Inherent"};int[] counts={9,3,2,1,4};
        for(int s=0;s<sets.length;s++){text.append("pset ").append(sets[s]).append("\n");for(int n=0;n<counts[s];n++)text.append("power p").append(s).append("_").append(n).append(" ").append(sets[s]).append(" ").append(n).append("\n");}
        CpHudState state=CpHudState.parse(text.append("end\n").toString().getBytes(StandardCharsets.UTF_8));
        List<List<List<String[]>>> pages=state.powerPages(4,3);
        // Rows of 4: Archery 4+4+1, Devices 3, Fitness 2, Flight 1, Inherent 4 = seven rows, three pages.
        need(state.powerRows(4).size()==7&&pages.size()==3&&pages.get(0).size()==3&&pages.get(1).size()==3&&pages.get(2).size()==1,"pages: "+pages.size());
        need(pages.get(0).get(2).size()==1&&pages.get(0).get(2).get(0)[2].equals("Archery")&&pages.get(1).get(0).get(0)[2].equals("Devices")&&pages.get(1).get(2).get(0)[2].equals("Flight")
                &&pages.get(2).get(0).size()==4&&pages.get(2).get(0).get(0)[2].equals("Inherent"),"what each page shows");
        for(List<List<String[]>> page:pages)for(List<String[]> row:page)for(String[] power:row)need(power[2].equals(row.get(0)[2]),"one set a row");
        need(state.powerPageOf("Archery",4,3)==0&&state.powerPageOf("Fitness",4,3)==1&&state.powerPageOf("Inherent",4,3)==2&&state.powerPageOf("Nowhere",4,3)==0,"the page of a set");
        need(CpHudState.EMPTY.powerPages(4,3).isEmpty()&&state.powerPages(4,0).size()==7,"no powers: no pages; never fewer than a row a page");
        // The view draws them: 20 powers a row on a 1280 wide view, so five rows and two pages; a tap on a power of the third row names it and its set.
        android.app.Activity activity=new android.app.Activity();
        CpHudView view=new CpHudView(activity);
        CpInput in=new CpInput(new Record(),view::invalidate,new Clock());in.configure(CpScheme.defaults());view.bind(in);
        view.setState(state);
        view.beginEdit(new CpScheme.Draft(CpScheme.defaults()),new CpHudView.EditListener(){public void blockTapped(String button,int set){} public void sliceTapped(String ring,int index){} public void draftChanged(){}});
        view.onDraw(new android.graphics.Canvas());
        int down=android.view.MotionEvent.ACTION_DOWN,up=android.view.MotionEvent.ACTION_UP;
        // First page: Archery (9, one row), Devices, Fitness at y 176, 246, 316. Fitness has two powers, 58 apart about the middle.
        view.onTouchEvent(new android.view.MotionEvent(down,640-29,316));view.onTouchEvent(new android.view.MotionEvent(up,640-29,316));
        need("Fitness 0 · Fitness · drag it onto a block".equals(view.editInfo()),"third row: "+view.editInfo());
        view.onTouchEvent(new android.view.MotionEvent(down,640-29,246));view.onTouchEvent(new android.view.MotionEvent(up,640-29,246));
        need("Devices 0 · Devices · drag it onto a block".equals(view.editInfo())||"Devices 1 · Devices · drag it onto a block".equals(view.editInfo()),"second row: "+view.editInfo());
        // The second page by its set: Flight and Inherent.
        view.showPowerSet("Inherent");view.onDraw(new android.graphics.Canvas());
        view.onTouchEvent(new android.view.MotionEvent(down,640,176));view.onTouchEvent(new android.view.MotionEvent(up,640,176));
        need("Flight 0 · Flight · drag it onto a block".equals(view.editInfo()),"the next page: "+view.editInfo());
        need(CpHudView.PALETTE_ROWS==3,"three rows");
        System.out.println("herolayouts ok");
    }

    /** 14.0.6: the actions as bubbles to drag, and a ring arranged slice by slice. */
    static void ringEdit()throws IOException{
        // The actions by group, a group a row, rows of 19 on a 1280 wide view.
        List<List<String[]>> rows=CpHudView.actionRows(19);
        Set<String> seen=new HashSet<>();int count=0;
        for(List<String[]> row:rows){need(!row.isEmpty()&&row.size()<=19,"row size");for(String[] item:row){need(item[2].equals(row.get(0)[2]),"one group a row");need(CpAction.find(item[3])!=null&&CpAction.find(item[3]).label.equals(item[0]),"an action: "+item[3]);seen.add(item[3]);count++;}}
        need(count==CpAction.catalog().size()&&seen.size()==count,"every action once: "+count);
        need(rows.get(0).get(0)[2].equals("Rings")&&rows.get(0).size()==4&&rows.get(1).get(0)[2].equals("Power trays")&&rows.get(1).size()==19&&rows.get(2).size()==11,"rings, then the trays over two rows");
        // keepPowers: the travel ring of the default layout has eight powers by name; a hero with two keeps two.
        CpScheme.Draft d=new CpScheme.Draft(CpScheme.defaults());
        need(d.keepPowers("travel",Arrays.asList("sprint","Fly","Brawl"))==6,"six emptied");
        need("power:Sprint".equals(d.rings.get("travel").get(0))&&d.rings.get("travel").get(1)==null&&"power:Fly".equals(d.rings.get("travel").get(2))&&d.rings.get("travel").get(7)==null,"what stays: "+d.rings.get("travel"));
        need(d.keepPowers("travel",Arrays.asList("Sprint","Fly"))==0&&d.keepPowers("windows",new ArrayList<String>())==0&&d.keepPowers("nowhere",new ArrayList<String>())==0,"nothing more; other actions stay");
        d.build();

        android.app.Activity activity=new android.app.Activity();
        CpHudView view=new CpHudView(activity);
        CpInput in=new CpInput(new Record(),view::invalidate,new Clock());in.configure(CpScheme.defaults());view.bind(in);
        view.setState(CpHudState.parse("COHHUD 1\nseq 2\ngame 1 5\nui 0\npset Flight\npower fly Fly\npset Inherent\npower spr Sprint\nend\n".getBytes(StandardCharsets.UTF_8)));
        final CpScheme.Draft draft=new CpScheme.Draft(CpScheme.defaults());
        final List<String> taps=new ArrayList<>();
        view.beginEdit(draft,new CpHudView.EditListener(){public void blockTapped(String button,int set){taps.add(button);} public void sliceTapped(String ring,int index){taps.add(ring+"#"+index);} public void draftChanged(){}});
        int down=android.view.MotionEvent.ACTION_DOWN,move=android.view.MotionEvent.ACTION_MOVE,up=android.view.MotionEvent.ACTION_UP;
        // The actions in the list: the first row is the four rings, 58 apart about the middle, at y 176.
        need(!view.showsActions(),"powers first");
        view.showActions(true);view.onDraw(new android.graphics.Canvas());
        view.onTouchEvent(new android.view.MotionEvent(down,640-87,176));view.onTouchEvent(new android.view.MotionEvent(up,640-87,176));
        need("Travel ring · Rings · drag it onto a block".equals(view.editInfo()),"an action named: "+view.editInfo());
        // Dragged onto A (938,640): A opens the travel ring.
        view.onTouchEvent(new android.view.MotionEvent(down,640-87,176));view.onTouchEvent(new android.view.MotionEvent(move,800,400));view.onTouchEvent(new android.view.MotionEvent(move,938,640));
        view.onDraw(new android.graphics.Canvas());
        view.onTouchEvent(new android.view.MotionEvent(up,938,640));
        need("ring:travel".equals(draft.buttons.get("A").get(0))&&view.editInfo().contains("[alone: Travel ring]"),"an action dropped on A: "+draft.buttons.get("A"));
        // A ring arranged: eight slices about (640, 720-150), 104 out, slice 0 at the top.
        view.setEditRing("travel");view.onDraw(new android.graphics.Canvas());
        need("travel".equals(view.editRing())&&view.chosenSlice()==-1&&view.editInfo()==null,"ring mode");
        float cx=640,cy=570;
        // A tap on slice 1 (Super Speed, to the upper right) says what it holds and that this hero lacks it; a second tap asks for its menu.
        float x1=cx+(float)(104*Math.cos(Math.toRadians(-45))),y1=cy+(float)(104*Math.sin(Math.toRadians(-45)));
        view.onTouchEvent(new android.view.MotionEvent(down,x1,y1));view.onTouchEvent(new android.view.MotionEvent(up,x1,y1));
        need("Travel ring · slice 2: Super Speed · this hero does not have it".equals(view.editInfo())&&view.chosenSlice()==1&&taps.isEmpty(),"a slice named: "+view.editInfo());
        view.onTouchEvent(new android.view.MotionEvent(down,x1,y1));view.onTouchEvent(new android.view.MotionEvent(up,x1,y1));
        need(taps.equals(Collections.singletonList("travel#1")),"the slice's menu: "+taps);
        // Slice 2 holds Fly, which the hero has.
        view.onTouchEvent(new android.view.MotionEvent(down,cx+104,cy));view.onTouchEvent(new android.view.MotionEvent(up,cx+104,cy));
        need("Travel ring · slice 3: Fly".equals(view.editInfo()),"a power the hero has: "+view.editInfo());
        // An action dragged from the list onto slice 0 (top): Jump is in the third page's... found by its bubble.
        view.showActions(true);view.onDraw(new android.graphics.Canvas());
        // A ring cannot hold a ring: the first bubble of the first row is the travel ring.
        view.onTouchEvent(new android.view.MotionEvent(down,640-87,176));view.onTouchEvent(new android.view.MotionEvent(move,640,300));view.onTouchEvent(new android.view.MotionEvent(up,cx,cy-104));
        need("power:Sprint".equals(draft.rings.get("travel").get(0))&&"A ring cannot open another ring".equals(view.editInfo()),"refused: "+view.editInfo());
        // The hero's power Sprint (second row of the powers: Flight has Fly, Inherent has Sprint) onto slice 1.
        view.showActions(false);view.onDraw(new android.graphics.Canvas());
        view.onTouchEvent(new android.view.MotionEvent(down,640,246));view.onTouchEvent(new android.view.MotionEvent(move,700,400));view.onTouchEvent(new android.view.MotionEvent(move,x1,y1));
        view.onDraw(new android.graphics.Canvas());
        view.onTouchEvent(new android.view.MotionEvent(up,x1,y1));
        need("power:Sprint".equals(draft.rings.get("travel").get(1))&&"Travel ring · slice 2: Sprint".equals(view.editInfo()),"a power dropped on a slice: "+view.editInfo());
        // Slice 2 (Fly) dragged onto slice 0: exchanged.
        view.onTouchEvent(new android.view.MotionEvent(down,cx+104,cy));view.onTouchEvent(new android.view.MotionEvent(move,cx+40,cy-60));view.onTouchEvent(new android.view.MotionEvent(up,cx,cy-104));
        need("power:Fly".equals(draft.rings.get("travel").get(0))&&"power:Sprint".equals(draft.rings.get("travel").get(2)),"exchanged: "+draft.rings.get("travel"));
        // Slice 4 (bottom) dragged out of the ring: emptied. The HUD does not move in ring mode.
        float beforeX=draft.x;
        view.onTouchEvent(new android.view.MotionEvent(down,cx,cy+104));view.onTouchEvent(new android.view.MotionEvent(move,300,400));view.onTouchEvent(new android.view.MotionEvent(up,200,420));
        need(draft.rings.get("travel").get(4)==null&&view.editInfo().equals("Travel ring · slice 5: empty"),"emptied: "+view.editInfo());
        view.onTouchEvent(new android.view.MotionEvent(down,200,420));view.onTouchEvent(new android.view.MotionEvent(move,400,440));view.onTouchEvent(new android.view.MotionEvent(up,400,440));
        need(draft.x==beforeX,"the HUD stays");
        draft.build();
        // Back to the buttons.
        view.setEditRing(null);view.onDraw(new android.graphics.Canvas());
        view.onTouchEvent(new android.view.MotionEvent(down,938,640));view.onTouchEvent(new android.view.MotionEvent(up,938,640));
        need("A".equals(view.chosenButton())&&view.editRing()==null,"the buttons again");
        view.setEditRing("nowhere");need(view.editRing()==null,"an unknown ring");

        // The arranger: the list switch, the ring choice, the slice menu and the clean-up.
        final android.widget.FrameLayout root=new android.widget.FrameLayout(activity);
        final CpScheme[] saved={null};
        final CpHudState game=CpHudState.parse("COHHUD 1\nseq 3\ngame 1 5\nui 0\npower fly Fly\npower spr Sprint\nend\n".getBytes(StandardCharsets.UTF_8));
        CpHudEditor editor=new CpHudEditor(activity,root,view,new CpHudEditor.Host(){
            public CpHudState state(){return game;}
            public void save(CpScheme next,boolean alsoDefault){saved[0]=next;}
            public int hero(){return 0;} public String heroName(){return "this hero";} public boolean ownLayout(){return false;}
            public List<CpHeroSchemes.Entry> copies(){return new ArrayList<>();} public CpScheme copy(int from){return CpScheme.defaults();}
            public void closed(){}
        });
        editor.open(CpScheme.defaults());
        android.widget.LinearLayout bar=(android.widget.LinearLayout)((android.view.ViewGroup)root.children.get(0)).children.get(0);
        List<String> labels=new ArrayList<>();for(android.view.View child:bar.children)labels.add(((android.widget.TextView)child).getText().toString());
        int list=labels.indexOf("List: powers (tap for actions)"),ring=labels.indexOf("Arranging: buttons (tap for a ring)");
        need(list>0&&ring>0,"bar: "+labels);
        bar.children.get(list).performClick();
        need(view.showsActions()&&((android.widget.TextView)bar.children.get(list)).getText().toString().equals("List: actions (tap for powers)"),"the list switch");
        bar.children.get(ring).performClick();
        need(android.app.AlertDialog.lastItems.length==5&&android.app.AlertDialog.lastItems[0].equals("The buttons")&&android.app.AlertDialog.lastItems[1].equals("The Travel ring"),"what to arrange");
        android.app.AlertDialog.choose(1);
        need("travel".equals(view.editRing())&&((android.widget.TextView)bar.children.get(ring)).getText().toString().equals("Arranging: Travel ring"),"the travel ring");
        // The slice menu: nothing.
        editor.sliceTapped("travel",3);
        need(android.app.AlertDialog.lastItems.length==5&&android.app.AlertDialog.lastItems[4].equals("Nothing"),"slice menu");
        android.app.AlertDialog.choose(4);
        // The clean-up: of the seven left, the hero has Sprint and Fly.
        bar.children.get(ring).performClick();
        need(android.app.AlertDialog.lastItems.length==6&&android.app.AlertDialog.lastItems[5].toString().startsWith("Empty the slices with powers this hero does not have"),"the clean-up is offered in a ring");
        android.app.AlertDialog.choose(5);
        bar.children.get(bar.children.size()-1).performClick();
        need(saved[0]!=null,"saved");
        List<String> travel=saved[0].rings.get("travel");
        need("power:Sprint".equals(travel.get(0))&&"power:Fly".equals(travel.get(2))&&Collections.frequency(travel,null)==6,"the ring after the clean-up: "+travel);
        System.out.println("ringedit ok");
    }

    /** 14.0.1: the arrange mode of the HUD (touch), its colours and its place, and the arranger's bar and menus. */
    static void arrange()throws IOException{
        Clock clock=new Clock();Record sink=new Record();
        android.app.Activity activity=new android.app.Activity();
        CpHudView view=new CpHudView(activity);
        CpInput in=new CpInput(sink,view::invalidate,clock);in.configure(CpScheme.defaults());view.bind(in);
        need(!view.editing()&&!view.onTouchEvent(new android.view.MotionEvent(android.view.MotionEvent.ACTION_DOWN,640,600)),"the HUD takes no touch outside the arrange mode");
        view.setState(CpHudState.parse("COHHUD 1\nseq 2\ngame 1 3\nui 0\nside 1\nslot 0 1 1000 0 Fire Blast\npower fly_fly Fly\npower sprint_sprint Sprint\nend\n".getBytes(StandardCharsets.UTF_8)));
        final List<String> taps=new ArrayList<>();final int[] changes={0};
        CpScheme.Draft draft=new CpScheme.Draft(CpScheme.defaults());
        view.beginEdit(draft,new CpHudView.EditListener(){
            public void blockTapped(String button,int set){taps.add(button+"/"+set);}
            public void draftChanged(){changes[0]++;}
            public void sliceTapped(String ring,int index){taps.add(ring+"#"+index);}
        });
        need(view.editing()&&view.isClickable(),"arranging: the view takes touch");
        view.onDraw(new android.graphics.Canvas());          // blocks are where they were drawn (1280x720: design units are pixels)
        int down=android.view.MotionEvent.ACTION_DOWN,move=android.view.MotionEvent.ACTION_MOVE,up=android.view.MotionEvent.ACTION_UP;
        // 14.0.5: a tap on A's block says what A does (every set, the one shown in brackets); it asks for no menu yet.
        need(view.editInfo()==null&&view.chosenButton()==null,"nothing tapped yet");
        need(view.onTouchEvent(new android.view.MotionEvent(down,938,640))&&view.onTouchEvent(new android.view.MotionEvent(up,939,641)),"touch taken");
        need(taps.isEmpty()&&"A".equals(view.chosenButton()),"the first tap chooses: "+taps);
        need(view.editInfo().equals("A · [alone: Jump]   LT: First tray · slot 1   RT: Second tray · slot 1   LT + RT: Third tray · slot 1"),"what A does: "+view.editInfo());
        view.onDraw(new android.graphics.Canvas());          // the plate is drawn
        // A tap on the block that is chosen asks for its menu, in the set shown.
        view.onTouchEvent(new android.view.MotionEvent(down,938,640));view.onTouchEvent(new android.view.MotionEvent(up,939,641));
        need(taps.equals(Collections.singletonList("A/0"))&&changes[0]==0,"tap: "+taps);
        // Another set shown: the words follow.
        view.setEditSet(1);view.onDraw(new android.graphics.Canvas());
        need(view.editInfo().startsWith("A · alone: Jump   [LT: First tray · slot 1]"),"the set shown is marked: "+view.editInfo());
        view.onTouchEvent(new android.view.MotionEvent(down,560,684));view.onTouchEvent(new android.view.MotionEvent(up,560,684));
        need(taps.size()==1&&"L3".equals(view.chosenButton())&&view.editInfo().startsWith("L3 · alone: "),"another block is chosen first: "+view.editInfo());
        view.onTouchEvent(new android.view.MotionEvent(down,560,684));view.onTouchEvent(new android.view.MotionEvent(up,560,684));
        need(taps.get(1).equals("L3/1"),"a small block, with LT shown: "+taps);
        // A tap on one of the hero's powers names it (two powers, 58 apart, at y 176); a tap on nothing clears the words.
        view.onTouchEvent(new android.view.MotionEvent(down,640-29,176));view.onTouchEvent(new android.view.MotionEvent(up,640-29,176));
        need("Fly · drag it onto a block".equals(view.editInfo())&&view.chosenButton()==null&&taps.size()==2,"a power's name: "+view.editInfo());
        view.onTouchEvent(new android.view.MotionEvent(down,300,420));view.onTouchEvent(new android.view.MotionEvent(up,300,420));
        need(view.editInfo()==null,"a tap beside everything: no words");
        // A drag from A onto Y exchanges the two in the set shown (LT: tray slots 1 and 4).
        view.onTouchEvent(new android.view.MotionEvent(down,938,640));view.onTouchEvent(new android.view.MotionEvent(move,938,600));view.onDraw(new android.graphics.Canvas());
        view.onTouchEvent(new android.view.MotionEvent(move,938,556));view.onTouchEvent(new android.view.MotionEvent(up,938,556));
        need(draft.buttons.get("A").get(1).equals("slot:4")&&draft.buttons.get("Y").get(1).equals("slot:1")&&draft.buttons.get("A").get(0).equals("jump")&&changes[0]==1&&taps.size()==2,"drag exchanges, and is no tap");
        // A block dropped on nothing stays what it was.
        view.onDraw(new android.graphics.Canvas());
        view.onTouchEvent(new android.view.MotionEvent(down,938,640));view.onTouchEvent(new android.view.MotionEvent(move,640,300));view.onTouchEvent(new android.view.MotionEvent(up,640,300));
        need(draft.buttons.get("A").get(1).equals("slot:4")&&changes[0]==1,"dropped beside every block");
        // One of the hero's powers, from the row at the top, dropped on X: X uses that power by name in the set shown.
        // Two powers, centred at the view's middle 58 apart, at y 176.
        view.onTouchEvent(new android.view.MotionEvent(down,640+29,176));view.onTouchEvent(new android.view.MotionEvent(move,760,400));view.onDraw(new android.graphics.Canvas());
        view.onTouchEvent(new android.view.MotionEvent(move,872,600));view.onTouchEvent(new android.view.MotionEvent(up,872,600));
        need("power:Sprint".equals(draft.buttons.get("X").get(1))&&changes[0]==2,"a power dropped on X: "+draft.buttons.get("X"));
        need("X".equals(view.chosenButton())&&view.editInfo().contains("[LT: Sprint]"),"the block says what it does now: "+view.editInfo());
        // A drag that starts on no block moves the whole HUD by the same part of the view.
        view.onTouchEvent(new android.view.MotionEvent(down,640,360));view.onTouchEvent(new android.view.MotionEvent(move,512,288));view.onTouchEvent(new android.view.MotionEvent(up,512,288));
        need(Math.abs(draft.x+.1f)<1e-4&&Math.abs(draft.y+.1f)<1e-4&&changes[0]==3,"moved: "+draft.x+" "+draft.y);
        // The blocks follow: A is now 128 to the left and 72 up, and a tap there finds it.
        view.onDraw(new android.graphics.Canvas());
        view.onTouchEvent(new android.view.MotionEvent(down,938-128,640-72));view.onTouchEvent(new android.view.MotionEvent(up,938-128,640-72));
        need(taps.size()==2&&"A".equals(view.chosenButton()),"the moved block is chosen");
        view.onTouchEvent(new android.view.MotionEvent(down,938-128,640-72));view.onTouchEvent(new android.view.MotionEvent(up,938-128,640-72));
        need(taps.get(2).equals("A/1"),"the moved block: "+taps);
        // A cancelled move goes back.
        view.onTouchEvent(new android.view.MotionEvent(down,100,300));view.onTouchEvent(new android.view.MotionEvent(move,400,300));
        view.onTouchEvent(new android.view.MotionEvent(android.view.MotionEvent.ACTION_CANCEL,400,300));
        need(Math.abs(draft.x+.1f)<1e-4,"cancelled move");
        view.endEdit();
        need(!view.editing()&&!view.isClickable()&&!view.onTouchEvent(new android.view.MotionEvent(down,938,640)),"done: no touch again");
        // Outside the arrange mode the HUD is drawn at the scheme's place, in the side's colour, and never off the view.
        CpScheme.Draft corner=new CpScheme.Draft(CpScheme.defaults());corner.place(.5f,-.85f);in.configure(corner.build());in.activate(true);
        view.onDraw(new android.graphics.Canvas());

        // The arranger: its bar is added over the game, a tap's menu assigns a tray slot, Save writes the scheme.
        android.widget.FrameLayout root=new android.widget.FrameLayout(activity);
        final CpScheme[] saved={null};final boolean[] closed={false},savedDefault={false};final int[] hero={0};
        final File layouts=java.nio.file.Files.createTempDirectory("cp-layouts").toFile();
        final CpHeroSchemes store=new CpHeroSchemes(layouts);
        final CpHudState game=CpHudState.parse("COHHUD 1\nseq 2\ngame 1 3\nui 0\npower fly_fly Fly\npower bad|name Bad\nend\n".getBytes(StandardCharsets.UTF_8));
        CpHudEditor editor=new CpHudEditor(activity,root,view,new CpHudEditor.Host(){
            public void save(CpScheme next,boolean alsoDefault){saved[0]=next;savedDefault[0]=alsoDefault;}
            public int hero(){return hero[0];}
            public String heroName(){return "Prima";}
            public boolean ownLayout(){return store.hasOwn(hero[0]);}
            public List<CpHeroSchemes.Entry> copies(){return store.others(hero[0]);}
            public CpScheme copy(int from){return store.load(from).scheme;}
            public void closed(){closed[0]=true;}
            public CpHudState state(){return game;}
        });
        editor.open(CpScheme.defaults());
        need(editor.isOpen()&&view.editing()&&root.children.size()==1,"the bar is on the game");
        android.widget.LinearLayout bar=(android.widget.LinearLayout)((android.view.ViewGroup)root.children.get(0)).children.get(0);
        List<String> labels=new ArrayList<>();for(android.view.View child:bar.children)labels.add(((android.widget.TextView)child).getText().toString());
        need(labels.get(0).equals("Showing: no trigger (tap to change)")&&labels.contains("Size −")&&labels.contains("Fainter")&&labels.contains("Colours: follow the game")
                &&labels.contains("HUD to the middle")&&labels.contains("Cancel")&&labels.get(labels.size()-1).equals("Save"),"bar: "+labels);
        need(labels.contains("Spare keys: 68 of 70"),"the spare keys are counted: "+labels);
        // The set button steps through the four sets; the colours through the three.
        bar.children.get(0).performClick();need(view.editSet()==1&&((android.widget.TextView)bar.children.get(0)).getText().toString().equals("Showing: hold LT (tap to change)"),"LT shown");
        bar.children.get(labels.indexOf("Colours: follow the game")).performClick();
        need(((android.widget.TextView)bar.children.get(labels.indexOf("Colours: follow the game"))).getText().toString().equals("Colours: hero blue"),"colours step");
        float alpha=view.getAlpha();bar.children.get(labels.indexOf("Fainter")).performClick();need(Math.abs(view.getAlpha()-(alpha-.1f))<1e-4,"fainter at once: "+view.getAlpha());
        // Tap LT + A: the menu, then "A tray slot", then the third tray's slot 7.
        editor.blockTapped("A",1);
        need(android.app.AlertDialog.lastItems.length==7&&android.app.AlertDialog.lastItems[0].equals("A tray slot…")&&android.app.AlertDialog.lastItems[6].equals("Nothing"),"menu");
        android.app.AlertDialog.choose(0);
        need(android.app.AlertDialog.lastItems.length==30&&android.app.AlertDialog.lastItems[0].equals("First tray · slot 1")&&android.app.AlertDialog.lastItems[26].equals("Third tray · slot 7"),"thirty slots");
        android.app.AlertDialog.choose(26);
        // LT + B: one of this hero's powers (a name the game could not take as a bind is not offered).
        editor.blockTapped("B",1);android.app.AlertDialog.choose(1);
        need(android.app.AlertDialog.lastItems.length==1&&android.app.AlertDialog.lastItems[0].equals("Fly"),"this hero's powers");
        android.app.AlertDialog.choose(0);
        // LT + X: nothing. RT + Y: another action (no ring and no tray slot among them).
        editor.blockTapped("X",1);android.app.AlertDialog.choose(6);
        editor.blockTapped("Y",2);android.app.AlertDialog.choose(2);
        List<String> others=new ArrayList<>();for(CharSequence item:android.app.AlertDialog.lastItems)others.add(item.toString());
        need(others.contains("Movement · Jump")&&others.contains("Controller and mouse · Right stick: mouse look / free cursor")&&others.indexOf("Windows · Map window")>0,"other actions: "+others.subList(0,4));
        for(String other:others)need(!other.contains("tray")&&!other.endsWith(" ring"),"not here: "+other);
        android.app.AlertDialog.choose(others.indexOf("Windows · Map window"));
        need(saved[0]==null&&!closed[0],"nothing is saved before Save");
        bar.children.get(bar.children.size()-1).performClick();
        need(saved[0]!=null&&closed[0]&&!editor.isOpen()&&!view.editing()&&root.children.isEmpty(),"Save writes and closes");
        need(saved[0].action("A",1).equals("alt2slot:7")&&saved[0].action("B",1).equals("power:Fly")&&saved[0].action("X",1)==null&&saved[0].action("Y",2).equals("window:map")
                &&saved[0].theme.equals("hero")&&Math.abs(saved[0].opacity-.8f)<1e-4&&saved[0].action("A",0).equals("jump"),"what was arranged is what is saved");
        // Cancel keeps nothing.
        saved[0]=null;closed[0]=false;editor.open(CpScheme.defaults());editor.blockTapped("A",0);android.app.AlertDialog.choose(6);
        android.widget.LinearLayout bar2=(android.widget.LinearLayout)((android.view.ViewGroup)root.children.get(0)).children.get(0);
        bar2.children.get(bar2.children.size()-2).performClick();
        need(saved[0]==null&&closed[0]&&root.children.isEmpty(),"Cancel");
        // 14.0.5: with a hero in the world Save asks whom the layout is for; the default one can be taken as a start.
        hero[0]=7;saved[0]=null;closed[0]=false;
        CpScheme.Draft other=new CpScheme.Draft(CpScheme.defaults());other.buttons.get("A").set(0,"autorun");other.opacity=.5f;
        store.save(0,null,other.build());
        CpScheme.Draft third=new CpScheme.Draft(CpScheme.defaults());third.buttons.get("A").set(0,"follow");
        store.save(9,"Ralakar",third.build());
        editor.open(CpScheme.defaults());
        android.widget.LinearLayout bar3=(android.widget.LinearLayout)((android.view.ViewGroup)root.children.get(0)).children.get(0);
        List<String> labels3=new ArrayList<>();for(android.view.View child:bar3.children)labels3.add(((android.widget.TextView)child).getText().toString());
        need(labels3.contains("Copy from…"),"bar: "+labels3);
        bar3.children.get(labels3.indexOf("Copy from…")).performClick();
        need(android.app.AlertDialog.lastItems.length==2&&android.app.AlertDialog.lastItems[0].equals("The default layout")&&android.app.AlertDialog.lastItems[1].equals("Ralakar's layout"),"layouts to copy");
        android.app.AlertDialog.choose(1);
        bar3.children.get(bar3.children.size()-1).performClick();
        need(saved[0]==null&&android.app.AlertDialog.lastItems.length==2&&android.app.AlertDialog.lastItems[0].equals("For Prima only")
                &&android.app.AlertDialog.lastItems[1].toString().startsWith("For Prima, and as the default"),"Save asks whom it is for");
        android.app.AlertDialog.choose(0);
        need(saved[0]!=null&&!savedDefault[0]&&closed[0]&&saved[0].action("A",0).equals("follow"),"the copied layout, saved for the hero only");
        saved[0]=null;editor.open(CpScheme.defaults());
        bar3=(android.widget.LinearLayout)((android.view.ViewGroup)root.children.get(0)).children.get(0);
        bar3.children.get(labels3.indexOf("Copy from…")).performClick();android.app.AlertDialog.choose(0);
        need(Math.abs(view.getAlpha()-.5f)<1e-4,"the copy shows at once");
        bar3.children.get(bar3.children.size()-1).performClick();android.app.AlertDialog.choose(1);
        need(saved[0]!=null&&savedDefault[0]&&saved[0].action("A",0).equals("autorun")&&Math.abs(saved[0].opacity-.5f)<1e-4,"saved for the hero and as the default");
        System.out.println("arrange ok");
    }

    /** 0.13.100: mouse look on the right stick: the chords, the parked pointer, the stick, the switch. */
    static void look(){
        Record sink=new Record();Clock clock=new Clock();CpInput in=input(sink,clock);Aim aim=new Aim();in.setLook(aim);
        need(in.lookMode()&&!in.lookParked(),"mouse look is the mode; nothing is parked before the binds are loaded");
        in.tick();need(sink.take().isEmpty()&&aim.take().isEmpty()&&aim.aims==0,"not ready: no chord, no pointer");
        need(!in.look(1f,0f,.18f),"not parked: the stick is the cursor's");
        in.look(0f,0f,.18f);
        // Ready (a hero in the world, the binds loaded): the look-on chord, a tap; the pointer parks at once.
        in.setLookReady(true);in.tick();
        need(sink.take().equals(LOOK_ON_DOWN)&&aim.take().equals(Collections.singletonList("park"))&&in.lookParked(),"the look-on chord, and the pointer parks");
        need(aim.aims==1&&aim.x==0&&aim.y==0,"parked at the middle");
        tapUp(in,clock,sink,LOOK_ON_UP,"the chord is a tap");
        // Without the game's word: pressed twice more, LOOK_BLIND_RETRY_MS apart, then no more.
        clock.t+=CpInput.LOOK_BLIND_RETRY_MS-CpInput.TAP_MS-1;in.tick();need(sink.take().isEmpty(),"not before the wait");
        clock.t+=1;in.tick();need(sink.take().equals(LOOK_ON_DOWN),"second press");tapUp(in,clock,sink,LOOK_ON_UP,"tap");
        clock.t+=CpInput.LOOK_BLIND_RETRY_MS;in.tick();need(sink.take().equals(LOOK_ON_DOWN),"third press");tapUp(in,clock,sink,LOOK_ON_UP,"tap");
        clock.t+=10*CpInput.LOOK_BLIND_RETRY_MS;in.tick();need(sink.take().isEmpty(),"no fourth press without the game's word");
        // The stick: past the deadzone, rescaled and curved, the direction kept; inside the deadzone nothing.
        need(in.look(1f,0f,.18f),"parked: the stick is the look's");
        clock.t+=16;in.tick();need(aim.x==1f&&aim.y==0f,"full right: "+aim.x);
        in.look(.59f,0f,.18f);clock.t+=16;in.tick();
        need(Math.abs(aim.x-(float)Math.pow(.5,CpInput.LOOK_CURVE))<1e-4&&aim.y==0,"half way past the deadzone, curved: "+aim.x);
        in.look(0f,-1f,.18f);clock.t+=16;in.tick();need(aim.x==0&&aim.y==-1f,"up");
        in.look(.6f,.8f,.18f);clock.t+=16;in.tick();need(Math.abs(aim.x-.6f)<1e-4&&Math.abs(aim.y-.8f)<1e-4,"a diagonal at full deflection keeps its direction");
        in.look(.1f,.1f,.18f);clock.t+=16;in.tick();need(aim.x==0&&aim.y==0,"inside the deadzone");
        in.look(Float.NaN,1f,.18f);clock.t+=16;in.tick();need(aim.x==0&&aim.y==0,"a bad sample is no deflection");
        // The beat: with the stick still, the pointer is aimed again about every LOOK_BEAT_MS with the next of four
        // beats (every third one LOOK_BEAT_VARY_MS later, so no steady frame time of the game falls in step).
        in.look(1f,0f,.18f);clock.t+=CpInput.LOOK_BEAT_MS+CpInput.LOOK_BEAT_VARY_MS;in.tick();
        int quiet=aim.aims,beat=aim.beat;List<Long> gaps=new ArrayList<>();long last=clock.t;
        for(int i=0;i<3000&&gaps.size()<9;i++){
            clock.t+=1;in.tick();
            if(aim.aims!=quiet){need(aim.aims==quiet+1&&aim.beat==(beat+1)%4&&aim.x==1f,"each beat is the next of four, the aim unchanged");quiet=aim.aims;beat=aim.beat;gaps.add(clock.t-last);last=clock.t;}
        }
        Collections.sort(gaps);
        need(gaps.size()==9&&gaps.get(0)==CpInput.LOOK_BEAT_MS&&gaps.get(5)==CpInput.LOOK_BEAT_MS&&gaps.get(6)==CpInput.LOOK_BEAT_MS+CpInput.LOOK_BEAT_VARY_MS
            &&gaps.get(8)==CpInput.LOOK_BEAT_MS+CpInput.LOOK_BEAT_VARY_MS,"six beats on time, three later: "+gaps);
        clock.t+=10;in.tick();need(aim.aims==quiet,"nothing changed, no beat due: no pointer event");
        // An open ring has the stick: the look rests.
        press(in,"DpadUp");clock.t+=16;in.tick();need(aim.x==0&&aim.y==0&&in.lookParked(),"a ring: the camera rests, the pointer stays parked");
        in.point(0f,-1f);clock.t+=600;release(in,"DpadUp");sink.take();clock.t+=CpInput.TAP_MS;in.tick();sink.take();
        clock.t+=16;in.tick();need(aim.x==1f,"the ring closed: the stick turns again");
        // The game's word: on. Nothing more is pressed.
        in.setLookReport(true,true);clock.t+=5000;in.tick();need(sink.take().isEmpty(),"reported on: quiet");
        // The game ended the look itself (a zone load, its own watch): pressed again after LOOK_RETRY_MS.
        in.setLookReport(true,false);in.tick();need(sink.take().equals(LOOK_ON_DOWN)&&in.lookParked(),"the game dropped the look: asked again");
        tapUp(in,clock,sink,LOOK_ON_UP,"tap");
        clock.t+=CpInput.LOOK_RETRY_MS-CpInput.TAP_MS-1;in.tick();need(sink.take().isEmpty(),"not before LOOK_RETRY_MS");
        clock.t+=1;in.tick();need(sink.take().equals(LOOK_ON_DOWN),"and again");tapUp(in,clock,sink,LOOK_ON_UP,"tap");
        in.setLookReport(true,true);
        // A dialog of the game wants the cursor: the look-off chord; the pointer rests at the middle and stays
        // parked until the game says the look is off and LOOK_SETTLE_MS have passed; then A clicks at the cursor.
        aim.take();in.setDialogOpen(true);clock.t+=16;in.tick();
        need(sink.take().equals(LOOK_OFF_DOWN)&&in.lookParked()&&aim.x==0&&aim.y==0&&aim.take().isEmpty(),"a dialog: look off, still parked, at rest");
        tapUp(in,clock,sink,LOOK_OFF_UP,"tap");
        clock.t+=CpInput.LOOK_SETTLE_MS;in.tick();need(in.lookParked()&&aim.take().isEmpty(),"the game still reports the look: parked");
        in.setLookReport(true,false);in.tick();need(!in.lookParked()&&aim.take().equals(Collections.singletonList("free")),"reported off: the cursor is back");
        need(in.pointerAwake()&&!in.look(1f,0f,.18f),"the dialog has the cursor; the stick moves it");
        press(in,"A");need(sink.take().equals(Collections.singletonList("MouseLeft+")),"A clicks in the dialog");release(in,"A");sink.take();
        clock.t+=5000;in.tick();need(sink.take().isEmpty(),"off and reported off: quiet");
        // The dialog closes: mouse look again.
        in.setDialogOpen(false);in.tick();need(sink.take().equals(LOOK_ON_DOWN)&&aim.take().equals(Collections.singletonList("park")),"after the dialog: look on");
        tapUp(in,clock,sink,LOOK_ON_UP,"tap");in.setLookReport(true,true);
        // The switch (R3): free cursor, and back.
        press(in,"R3");release(in,"R3");need(!in.lookMode()&&in.hint().equals("Free cursor")&&sink.take().isEmpty(),"R3 switches to the free cursor: "+in.hint());
        in.tick();need(sink.take().equals(LOOK_OFF_DOWN),"look off");tapUp(in,clock,sink,LOOK_OFF_UP,"tap");
        in.setLookReport(true,false);clock.t+=CpInput.LOOK_SETTLE_MS;in.tick();need(!in.lookParked()&&aim.take().equals(Collections.singletonList("free")),"free");
        // Free cursor is 0.13.99's right stick: it wakes the pointer, A clicks for four seconds.
        in.pointerActivity();need(in.pointerAwake(),"the free cursor wakes");clock.t+=CpInput.POINTER_AWAKE_MS;in.tick();
        press(in,"R3");release(in,"R3");need(in.lookMode()&&in.hint().equals("Mouse look"),"R3 switches back");
        in.tick();need(sink.take().equals(LOOK_ON_DOWN)&&aim.take().equals(Collections.singletonList("park")),"look on");tapUp(in,clock,sink,LOOK_ON_UP,"tap");
        in.setLookReport(true,true);
        // The pointer never wakes while parked: A jumps.
        in.pointerActivity();need(!in.pointerAwake(),"parked: no cursor to wake");
        // A held chord (jump) is not cut by the look chord: the change waits for it.
        press(in,"A");need(sink.take().equals(Arrays.asList("ControlLeft+","F1+")),"jump");
        in.setDialogOpen(true);clock.t+=200;in.tick();need(sink.take().isEmpty()&&in.lookParked(),"jump is held: the look chord waits, the pointer stays parked");
        in.setDialogOpen(false);release(in,"A");need(sink.take().equals(Arrays.asList("F1-","ControlLeft-")),"jump up");
        in.tick();need(sink.take().isEmpty(),"the dialog is gone again: nothing to change");
        // A finger on the game asks for the cursor.
        in.touched();need(!in.lookMode()&&in.hint().equals("Free cursor"),"a touch: free cursor");
        in.tick();need(sink.take().equals(LOOK_OFF_DOWN),"look off after the touch");tapUp(in,clock,sink,LOOK_OFF_UP,"tap");
        in.setLookReport(true,false);clock.t+=CpInput.LOOK_SETTLE_MS;in.tick();aim.take();
        in.touched();need(!in.lookMode(),"a touch in free cursor changes nothing");
        // A full-screen menu of the game (the character list): no look; back in the world it returns.
        press(in,"R3");release(in,"R3");in.tick();sink.take();tapUp(in,clock,sink,LOOK_ON_UP,"tap");in.setLookReport(true,true);aim.take();
        in.setMenus(true);in.tick();need(sink.take().equals(LOOK_OFF_DOWN),"menus: look off");tapUp(in,clock,sink,LOOK_OFF_UP,"tap");
        in.setLookReport(true,false);clock.t+=CpInput.LOOK_SETTLE_MS;in.tick();need(!in.lookParked(),"menus: the cursor");
        in.setMenus(false);in.tick();need(sink.take().equals(LOOK_ON_DOWN)&&in.lookParked(),"in the world again: look on");tapUp(in,clock,sink,LOOK_ON_UP,"tap");
        in.setLookReport(true,true);
        // Capture off (the options menu): the stick is let go and the pointer rests; the look is asked again on return
        // when the game dropped it meanwhile (its watch ends a look it hears nothing from).
        in.look(1f,0f,.18f);clock.t+=16;in.tick();need(aim.x==1f,"turning");
        in.activate(false);need(aim.x==0&&aim.y==0&&in.lookParked(),"capture off: the pointer rests at the middle, still parked");
        in.setLookReport(true,false);in.activate(true);clock.t+=3000;in.tick();
        need(sink.take().equals(LOOK_ON_DOWN),"back: the look is asked again");tapUp(in,clock,sink,LOOK_ON_UP,"tap");
        // Not taken many times over: the presses slow down.
        for(int i=0;i<CpInput.LOOK_FAST_TRIES;i++){clock.t+=CpInput.LOOK_RETRY_MS;in.tick();sink.take();clock.t+=CpInput.TAP_MS;in.tick();sink.take();}
        clock.t+=CpInput.LOOK_RETRY_MS;in.tick();need(sink.take().isEmpty(),"after LOOK_FAST_TRIES the wait is longer");
        clock.t+=CpInput.LOOK_SLOW_RETRY_MS;in.tick();need(sink.take().equals(LOOK_ON_DOWN),"but it is still asked");tapUp(in,clock,sink,LOOK_ON_UP,"tap");
        // Another session, or the layer switched off: nothing known, the pointer free, the mode the scheme's.
        in.touched();in.lookReset();
        need(!in.lookParked()&&in.lookMode()&&aim.take().contains("free"),"reset frees the pointer");
        clock.t+=5000;in.tick();need(sink.take().isEmpty()&&!in.lookParked(),"after a reset nothing is pressed until the binds are loaded again");
        // The setting: start as the free cursor. Nothing is pressed until R3 asks for mouse look.
        CpScheme.Draft d=new CpScheme.Draft(CpScheme.defaults());d.look=false;in.configure(d.build());in.setLookReady(true);
        clock.t+=100;in.tick();need(!in.lookMode()&&sink.take().isEmpty()&&!in.lookParked(),"free cursor from the start");
        press(in,"R3");release(in,"R3");in.tick();need(sink.take().equals(LOOK_ON_DOWN)&&in.lookParked(),"mouse look on request");
        // Mouse look leaves the left stick alone: in the game's default profile A and D already step sideways
        // (upstream/i24/data/menu/defaultkey/defaultkeybindings.kb: a "+left", d "+right"; q and e turn).
        need(CpInput.baseLayers(ControllerInput.defaults()).get(0).bindings.get("LeftLeft").equals("KeyA")&&ControllerBridge.MOVEMENT.equals(new HashSet<>(Arrays.asList("KeyW","KeyA","KeyS","KeyD","Space"))),"the left stick is as it was");
        // The pointer parks before the look-on chord goes out (the game keeps the cursor's place when its look
        // begins: that place is the middle, where the cursor shows again afterwards).
        final Record shared=new Record();Clock clock2=new Clock();CpInput ordered=input(shared,clock2);
        ordered.setLook(new CpInput.Look(){
            public void parked(boolean parked){shared.out.add(parked?"park":"free");}
            public void aim(float x,float y,int beat){shared.out.add("aim");}
        });
        ordered.setLookReady(true);ordered.tick();
        need(shared.take().equals(Arrays.asList("park","ControlLeft+","F11+","aim")),"park, then the chord, then the first aim");
        System.out.println("look ok");
    }

    /** What client patch 0143 (win/input.c, armportStickLookFrame) reads from a pointer: the deflection per axis. */
    static float[] gameReads(int px,int py,int width,int height){
        int ox=(px-width/2)&~1,oy=(py-height/2)&~1;
        int reach=Math.max(40,height*2/5),rest=reach/10;
        float[] out=new float[2];int[] offset={ox,oy};
        for(int axis=0;axis<2;axis++){
            int size=Math.abs(offset[axis]);
            if(size<=rest)continue;
            float deflection=Math.min(1f,(float)(size-rest)/(float)(reach-rest));
            out[axis]=offset[axis]<0?-deflection:deflection;
        }
        return out;
    }
    /** 0.13.100: where the parked pointer goes, and that the game reads the stick back from it. */
    static void lookGeometry(){
        need(CpLook.reach(600)==240&&CpLook.rest(600)==24&&CpLook.reach(50)==40&&CpLook.rest(50)==4,"reach and rest");
        for(int[] size:new int[][]{{800,600},{1024,768},{640,480},{1280,720}}){
            int w=size[0],h=size[1];float step=1f/(CpLook.reach(h)-CpLook.rest(h));
            need(Arrays.equals(CpLook.pointer(0,0,0,w,h),new int[]{w/2,h/2})&&Arrays.equals(CpLook.pointer(0,0,1,w,h),new int[]{w/2+1,h/2})
                &&Arrays.equals(CpLook.pointer(0,0,2,w,h),new int[]{w/2,h/2+1})&&Arrays.equals(CpLook.pointer(0,0,3,w,h),new int[]{w/2+1,h/2+1}),"at rest: the middle, and the four beats beside it");
            need(Arrays.equals(gameReads(w/2+1,h/2+1,w,h),new float[]{0,0})&&Arrays.equals(gameReads(w/2+3,h/2-3,w,h),new float[]{0,0}),"the game reads no turn at rest, whatever the beat, nor a few pixels off");
            for(int i=-100;i<=100;i++)for(int j=-100;j<=100;j+=25){
                float x=i/100f,y=j/100f;
                int[] a=CpLook.pointer(x,y,0,w,h);
                need(a[0]>=0&&a[0]<w&&a[1]>=0&&a[1]<h&&(a[0]-w/2)%2==0&&(a[1]-h/2)%2==0,"inside the game, even: "+x+" "+y);
                float[] ra=gameReads(a[0],a[1],w,h);
                Set<String> places=new HashSet<>();
                for(int beat=0;beat<CpLook.BEATS;beat++){
                    int[] b=CpLook.pointer(x,y,beat,w,h);float[] rb=gameReads(b[0],b[1],w,h);
                    need(b[0]==a[0]+(beat&1)&&b[1]==a[1]+(beat>>1)&&ra[0]==rb[0]&&ra[1]==rb[1],"the beat moves the pointer by a pixel and changes nothing the game reads");
                    places.add(b[0]+","+b[1]);
                }
                need(places.size()==4,"four beats, four places");
                need(Math.abs(ra[0]-x)<=2*step&&Math.abs(ra[1]-y)<=2*step,"the game reads the stick back: "+x+" "+y+" -> "+ra[0]+" "+ra[1]);
                if(x==0)need(ra[0]==0,"no turn sideways without deflection");
                if(y==0)need(ra[1]==0,"no turn up or down without deflection");
            }
            need(gameReads(CpLook.pointer(1,0,0,w,h)[0],h/2,w,h)[0]==1f&&gameReads(CpLook.pointer(-1,0,1,w,h)[0],h/2,w,h)[0]==-1f
                &&gameReads(w/2,CpLook.pointer(0,1,3,w,h)[1],w,h)[1]==1f&&gameReads(w/2,CpLook.pointer(0,-1,2,w,h)[1],w,h)[1]==-1f,"full deflection is full speed");
        }
        need(CpLook.offset(Float.NaN,600)==0&&CpLook.offset(5f,600)==240&&CpLook.offset(-5f,600)==-240,"bad and oversized deflections");
        System.out.println("lookgeometry ok");
    }

    /** 0.13.100: the game's picture files (client patch 0142). */
    static byte[] pictureBytes(int width,int height){
        byte[] data=new byte[CpIconStore.HEAD+width*height*4];
        byte[] magic="COHICON1".getBytes(StandardCharsets.US_ASCII);System.arraycopy(magic,0,data,0,8);
        data[8]=(byte)(width&255);data[9]=(byte)(width>>8);data[10]=(byte)(height&255);data[11]=(byte)(height>>8);
        for(int i=0;i<width*height;i++){int at=CpIconStore.HEAD+i*4;data[at]=(byte)(i%width);data[at+1]=(byte)(i/width);data[at+2]=(byte)0xcc;data[at+3]=(byte)(i==0?0:0xff);}
        return data;
    }
    static void pictures()throws IOException{
        byte[] data=pictureBytes(32,16);
        CpIconStore.Icon icon=CpIconStore.parse(data);
        need(icon!=null&&icon.width==32&&icon.height==16&&icon.argb.length==512,"size");
        // Red, green, blue, alpha bytes become ARGB; rows from the top.
        need(icon.argb[0]==0x000000cc&&icon.argb[1]==0xff0100cc&&icon.argb[32]==0xff0001cc&&icon.argb[511]==0xff1f0fcc,"pixels: "+Integer.toHexString(icon.argb[511]));
        need(CpIconStore.parse(pictureBytes(128,128))!=null&&CpIconStore.parse(pictureBytes(1,1))!=null,"limits");
        byte[] bad=data.clone();bad[0]='X';need(CpIconStore.parse(bad)==null,"magic");
        bad=data.clone();bad[12]=1;need(CpIconStore.parse(bad)==null,"the four zero bytes");
        bad=data.clone();bad[8]=0;need(CpIconStore.parse(bad)==null,"no width");
        bad=data.clone();bad[8]=(byte)129;need(CpIconStore.parse(bad)==null,"too wide");
        need(CpIconStore.parse(Arrays.copyOf(data,data.length-1))==null&&CpIconStore.parse(Arrays.copyOf(data,data.length+1))==null&&CpIconStore.parse(null)==null&&CpIconStore.parse(new byte[8])==null,"length must match");
        for(String ok:new String[]{"a","fireblast_flares","insp-heal_1","0123456789012345678901234567890123456789"})need(CpIconStore.validKey(ok),"key "+ok);
        for(String no:new String[]{null,"","A","a.b","a/b","../x","a b","01234567890123456789012345678901234567890"})need(!CpIconStore.validKey(no),"refused key "+no);
        need(CpIconStore.fileName("fire_blast").equals("consoleport-icon-fire_blast.rgba"),"file name");
        File dir=Files.createTempDirectory("cp-pictures").toFile();
        need(CpIconStore.read(dir,"fire_blast")==null,"absent");
        try(FileOutputStream out=new FileOutputStream(new File(dir,CpIconStore.fileName("fire_blast")))){out.write(data);}
        need(CpIconStore.read(dir,"fire_blast").width==32&&CpIconStore.read(dir,"../fire_blast")==null,"read from the folder, by a valid key only");
        try(FileOutputStream out=new FileOutputStream(new File(dir,CpIconStore.fileName("half")))){out.write(data,0,100);}
        need(CpIconStore.read(dir,"half")==null,"a short file is no picture");
        System.out.println("pictures ok");
    }

    // 14.0.9: what the game reports for the second-screen companion (client patch 0150).
    static void companion()throws Exception{
        String text="COHCOMPANION 1\nseq 7\ngame 1 12\nzone City_01_01\nbounds -1000 -2000 3000 2000 1\npos 1000 0 0 1000\nmappic map_city_01_01\n"
            +"mark 4 3000 -2000 Atlas Park Station\nmark 6 -1000 2000 \nmark 2 0 0 Atlas Plaza\nfuture line of a newer game\n"
            +"boost 25 0 Damage\nspow Fire Blast\nslot 20 1 Accuracy\nslot 21 0 Damage\nspow Fly\nslot 5 0 Flight Speed\n"
            +"salvage 3 Alchemical Silver\nrecipe 1 Damage (Recipe)\nend\n";
        CpCompanionState s=CpCompanionState.parse(text.getBytes(java.nio.charset.StandardCharsets.US_ASCII));
        need(s!=null&&s.seq==7&&s.inGame&&s.heroId==12&&s.zone.equals("City_01_01")&&s.hasBounds&&s.sections==1,"head");
        need(s.minX==-1000&&s.minZ==-2000&&s.maxX==3000&&s.maxZ==2000&&s.hasPosition&&s.x==1000&&s.z==0,"bounds and position");
        need("map_city_01_01".equals(s.mapPicture),"picture");
        need(s.marks().size()==3&&s.marks().get(0).type==CpCompanionState.MARK_TRAIN&&s.marks().get(0).name.equals("Atlas Park Station")
            &&s.marks().get(1).type==CpCompanionState.MARK_MISSION&&s.marks().get(1).name.isEmpty(),"marks");
        // The game draws x mirrored: the largest world x is the picture's left edge; z runs down the picture.
        float[] a=s.onMap(3000,-2000),b=s.onMap(-1000,2000),c=s.onMap(1000,0);
        need(a[0]==0f&&a[1]==0f&&b[0]==1f&&b[1]==1f&&c[0]==0.5f&&c[1]==0.5f,"on the map: "+a[0]+" "+a[1]+" "+b[0]+" "+b[1]+" "+c[0]+" "+c[1]);
        // Facing +z is down the picture (180 degrees); facing +x is to the picture's left (-90).
        need(Math.abs(Math.abs(s.headingOnMap())-180f)<0.01f,"heading "+s.headingOnMap());
        CpCompanionState west=CpCompanionState.parse("COHCOMPANION 1\nbounds 0 0 10 10 1\npos 1 1 1000 0\nend\n".getBytes(java.nio.charset.StandardCharsets.US_ASCII));
        need(Math.abs(west.headingOnMap()+90f)<0.01f,"heading west "+west.headingOnMap());
        need(s.boosts().size()==1&&s.boosts().get(0).first==25&&s.boosts().get(0).name.equals("Damage")&&s.boosts().get(0).power.isEmpty(),"tray enhancement");
        need(s.slotted().size()==3&&s.slotted().get(0).power.equals("Fire Blast")&&s.slotted().get(0).second==1&&s.slotted().get(2).power.equals("Fly")
            &&s.slotted().get(2).name.equals("Flight Speed"),"slotted");
        need(s.salvage().size()==1&&s.salvage().get(0).first==3&&s.salvage().get(0).name.equals("Alchemical Silver")
            &&s.recipes().size()==1&&s.recipes().get(0).name.equals("Damage (Recipe)"),"salvage and recipes");
        // Refused: no head, no end, too long, nothing.
        need(CpCompanionState.parse(null)==null&&CpCompanionState.parse(new byte[0])==null
            &&CpCompanionState.parse("COHHUD 1\nend\n".getBytes())==null&&CpCompanionState.parse("COHCOMPANION 1\nseq 1\n".getBytes())==null
            &&CpCompanionState.parse(new byte[CpCompanionState.MAX_BYTES+1])==null,"refused");
        // Bad numbers and bounds the wrong way round are ignored, not fatal; without bounds there is no place on the map.
        CpCompanionState odd=CpCompanionState.parse("COHCOMPANION 1\nbounds 5 5 1 1 1\npos x y 0 0\nmark a b c d\nboost z 0 Name\nmappic ../evil\ngame 0 0\nend\n".getBytes());
        need(odd!=null&&!odd.hasBounds&&!odd.hasPosition&&odd.marks().isEmpty()&&odd.boosts().isEmpty()&&odd.mapPicture==null&&!odd.inGame&&odd.onMap(0,0)==null
            &&odd.headingOnMap()==0f,"odd lines");
        // A zone map is larger than an icon: the icon parser refuses it, the map parser takes it up to MAP_SIDE.
        byte[] picture=new byte[16+200*100*4];
        System.arraycopy("COHICON1".getBytes(),0,picture,0,8);picture[8]=(byte)200;picture[10]=100;
        need(CpIconStore.parse(picture)==null&&CpIconStore.parse(picture,CpIconStore.MAP_SIDE)!=null&&CpIconStore.parse(picture,CpIconStore.MAP_SIDE).width==200
            &&CpIconStore.parse(picture,CpIconStore.MAP_SIDE+1)==null,"map picture");
        // The inspirations carried, one entry each.
        CpHudState hud=CpHudState.parse("COHHUD 1\nseq 1\ngame 1 3\ninsp insp_heal_1 Respite\ninsp insp_heal_1 Respite\ninsp insp_dmg_1 Enrage\nend\n".getBytes());
        need(hud!=null&&hud.inspirations().size()==3&&hud.inspirations().get(2)[0].equals("Enrage")&&hud.inspirations().get(2)[1].equals("insp_dmg_1"),"inspirations");
        System.out.println("companion ok");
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
        if(only.isEmpty()||only.equals("look"))look();
        if(only.isEmpty()||only.equals("lookgeometry"))lookGeometry();
        if(only.isEmpty()||only.equals("pictures"))pictures();
        if(only.isEmpty()||only.equals("entrylook"))entryLook();
        if(only.isEmpty()||only.equals("arrange"))arrange();
        if(only.isEmpty()||only.equals("follow"))follow();
        if(only.isEmpty()||only.equals("powersets"))powerSets();
        if(only.isEmpty()||only.equals("herolayouts"))heroLayouts();
        if(only.isEmpty()||only.equals("ringedit"))ringEdit();
        if(only.isEmpty()||only.equals("companion"))companion();
        if(only.equals("bindhash"))System.out.print(String.format("%08x",CpBindFile.generate(CpScheme.defaults()).hash()));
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
    def test_mouse_look_chords_parked_pointer_stick_and_switch(self): self.run_case('look')
    def test_the_parked_pointer_is_what_the_game_reads_the_stick_from(self): self.run_case('lookgeometry')
    def test_picture_files_of_the_game(self): self.run_case('pictures')
    # 14.0.1 (owner, 2026-12-07).
    def test_a_look_the_game_started_at_entry_is_taken_over_or_ended(self): self.run_case('entrylook')
    def test_arranging_the_hud_by_touch_and_the_arrangers_menus(self): self.run_case('arrange')
    def test_commands_wait_for_the_games_word_on_the_bind_file_and_rest_while_the_chat_line_is_open(self): self.run_case('follow')

    def test_the_arrangers_powers_are_grouped_by_power_set(self): self.run_case('powersets')

    def test_each_hero_has_its_own_layout_and_the_arranger_shows_three_rows_of_powers(self): self.run_case('herolayouts')

    def test_actions_are_bubbles_to_drag_and_a_ring_is_arranged_slice_by_slice(self): self.run_case('ringedit')
    # 14.0.9: the second-screen companion's file, the map's mirrored x, larger pictures, the inspirations carried.
    def test_the_second_screen_companions_file_and_map_geometry(self): self.run_case('companion')

    def test_the_controller_takes_the_layout_of_the_hero_the_game_names(self):
        controller = (JAVA / 'CpController.java').read_text()
        refresh = production_method(controller, 'void refresh(String session,')
        # Another hero than the one whose layout is in use, and no editor open: that hero's layout, before the bind file is written.
        take = refresh.index('if(enabled&&!dialogOpen&&heroId>0&&heroId!=schemeHero)useHero(heroId);')
        self.assertLess(take, refresh.index('writeBinds()'))
        use = production_method(controller, 'private void useHero(int hero)')
        self.assertIn('CpHeroSchemes.Loaded loaded=schemes.load(hero);', use)
        self.assertIn('schemeHero=hero;schemeOwn=loaded.own;', use)
        self.assertIn('if(!loaded.scheme.toJson().equals(input.scheme().toJson()))applyScheme(loaded.scheme);', use)
        apply = production_method(controller, 'private void applyScheme(CpScheme next)')
        for part in ('input.configure(next);', 'bindsDirty=true;nextLoadAttempt=0;bindsWrittenFor="";', 'if(writeBinds())bindsWrittenFor=seenSession;',
                     'host.entryLook(next.look?next.lookSpeed:0);'):
            self.assertIn(part, apply)
        save = production_method(controller, 'private void saveScheme(CpScheme next,boolean alsoDefault)')
        self.assertIn('int hero=saveHero();', save)
        self.assertIn('schemes.save(hero,hero>0?host.heroName():null,next);', save)
        self.assertIn('if(hero>0&&alsoDefault)schemes.save(0,null,next);', save)
        self.assertIn('schemeHero=hero;schemeOwn=hero>0;', save)
        self.assertIn('private int saveHero(){return game.gameKnown&&game.inGame&&game.heroId>0?game.heroId:0;}', controller)
        activity = (JAVA / 'ClientActivity.java').read_text()
        self.assertIn('@Override public String heroName(){return ClientRuntime.currentHeroName();}', activity)
        runtime = (JAVA / 'ClientRuntime.java').read_text()
        self.assertEqual(runtime.count('characterName = heroName = event.optString("name");'), 4)
        self.assertNotIn('characterName = event.optString("name");', runtime)

    def test_the_sum_of_the_bind_file_is_the_one_the_game_makes(self):
        """FNV-1a over the file's bytes, made here a third time; the C side is compiled in test_binds_follow_the_file."""
        def java_out(case):
            result = subprocess.run(['java', '-cp', str(self.classes), PACKAGE + '.CpDesktopTest', case], capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stderr)
            return result.stdout
        data, value = java_out('bindtext').encode('ascii'), 0x811c9dc5
        for byte in data:
            value = ((value ^ byte) * 16777619) & 0xffffffff
        self.assertEqual(java_out('bindhash'), '%08x' % (value or 1))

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
                                 {'format': 1, 'binds_linked': True, 'hud_requested': False, 'entry_look': None})
                # A file an earlier client left is removed whether or not this launch writes one.
                self.assertFalse((root / 'socket' / armport.CONTROLLER_HUD_FILE).exists())
                (root / 'socket' / armport.CONTROLLER_HUD_FILE).write_text('stale')
                os.environ['COH_CONSOLEPORT'] = '1'
                environment = client.controller_environment({})
                self.assertEqual(environment['ARMPORT_HUD_FILE'], 'Z:' + str(root / 'socket/consoleport-hud.txt').replace('/', '\\'))
                # 14.0.1 (client patch 0144): what the game does itself when a hero enters the world. Not asked: nothing.
                self.assertNotIn('ARMPORT_HUD_ENTRY', environment)
                for asked, given in (('180', '180'), ('0', '0'), ('60', '60'), ('360', '360')):
                    os.environ['COH_CONSOLEPORT_LOOK'] = asked
                    environment = client.controller_environment({})
                    self.assertEqual(environment['ARMPORT_HUD_ENTRY'], given)
                    self.assertEqual(client.ctx.report['controller_consoleport']['entry_look'], int(given))
                for refused in ('59', '361', '-1', '1e2', '180 ', '', 'on', '0180', '00'):
                    os.environ['COH_CONSOLEPORT_LOOK'] = refused
                    self.assertNotIn('ARMPORT_HUD_ENTRY', client.controller_environment({}), refused)
                # Without the state file the game has nothing to say about it: no entry either.
                os.environ['COH_CONSOLEPORT_LOOK'], os.environ['COH_CONSOLEPORT'] = '180', '0'
                self.assertNotIn('ARMPORT_HUD_ENTRY', client.controller_environment({}))
                os.environ['COH_CONSOLEPORT'] = '1'
                os.environ.pop('COH_CONSOLEPORT_LOOK')
                self.assertFalse((root / 'socket' / armport.CONTROLLER_HUD_FILE).exists())
                self.assertTrue(link.is_symlink())
                client.args = SimpleNamespace()
                environment = client.controller_environment({})
                self.assertEqual(client.ctx.report['controller_consoleport']['error_type'], 'FileNotFoundError')
                self.assertNotIn('ARMPORT_HUD_FILE', environment)
            finally:
                os.environ.pop('COH_CONSOLEPORT', None)
                os.environ.pop('COH_CONSOLEPORT_LOOK', None)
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
final class ClientRuntime {static void setConsolePortEnabled(Object context,boolean enabled){} static void setConsolePortEntryLook(Object context,int speed){} static String currentHeroName(){return null;}}
final class ClientService {
    boolean canSendGameCommand(ClientCommands.Command command){return true;}
    boolean requestGameCommand(ClientCommands.Command command,String name){return true;}
}
class ClientActivity extends android.app.Activity {
    ClientService service;CpController consolePort;android.widget.CheckBox consolePortBox;
    static final class Display {void setLookParked(boolean parked){} void lookAim(float x,float y,int beat){}}
    Display display=new Display();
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
