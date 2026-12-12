package io.github.russianranger.cohclientinteractive;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.DashPathEffect;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.RadialGradient;
import android.graphics.Rect;
import android.graphics.RectF;
import android.graphics.Shader;
import android.graphics.Typeface;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewConfiguration;
import java.util.*;

/**
 * ConsolePort controller layer: the button HUD over the game, drawn the way the approved mockup
 * draws it (integrations/consoleport/reference): ten button clusters, each a big icon for the
 * held set with three small icons for the LT, RT and LT+RT sets tucked behind it; the trigger
 * pills; the set banner; the radial ring while one is open; a small row for L3, View and R3.
 *
 * Geometry is the mockup's 1280x720 design scaled to the view and anchored to its bottom
 * centre. With the game's HUD state (client patch 0140) tray slots show a recharge sweep, a
 * dashed ring for a toggle that is on and a blue tint without endurance; and they show the
 * game's own picture of what the slot holds (client patch 0142; owner, 2026-12-03: "I would like
 * powers to maintain the graphics you would see normally"), as do buttons and ring slices bound
 * to a power or an inspiration by name. Until a picture has been read the slot shows the
 * power's initials, as in 0.13.99.
 * The view never takes touch, focus or accessibility focus; ClientActivity adds it between the
 * game surface and the cursor (the cursor stays on top) and below the options menu.
 *
 * 14.0.1 (owner, 2026-12-07): the HUD sits on a panel in the colour of the hero's side (blue
 * for heroes, red for villains: the game's own window colours; CpScheme.theme can fix one), it
 * can be moved (CpScheme.x, y), and it has an arrange mode (CpHudEditor): there, and only there,
 * it takes touch. A tap on a block opens that block's menu; a block dragged onto another
 * exchanges what the two do; one of the hero's powers dragged from the row at the top goes onto
 * the block it is dropped on; a drag that starts anywhere else moves the whole HUD.
 */
final class CpHudView extends View {
    /** {source, x, y, direction the small icons fan out}: the mockup's CL table. */
    private static final Object[][] CLUSTERS={{"DpadLeft",278,600,'L'},{"DpadUp",342,556,'U'},{"DpadRight",408,600,'R'},{"DpadDown",342,640,'D'},
            {"L1",558,600,'U'},{"R1",722,600,'U'},{"X",872,600,'L'},{"Y",938,556,'U'},{"B",1002,600,'R'},{"A",938,640,'D'}};
    /** Offsets of the LT, RT and LT+RT icons from the big icon's centre: the mockup's PET_OFF. */
    private static final Map<Character,int[][]> PETALS=new HashMap<>();
    static {
        PETALS.put('D',new int[][]{{-27,17},{27,17},{0,44}});PETALS.put('U',new int[][]{{-27,-17},{27,-17},{0,-44}});
        PETALS.put('L',new int[][]{{-17,-27},{-17,27},{-44,0}});PETALS.put('R',new int[][]{{17,-27},{17,27},{44,0}});
    }
    private static final String[][] SMALL={{"L3","560"},{"Select","640"},{"R3","720"}};
    static final int[] SET_COLORS={0xffc9d1dc,0xff3bc9db,0xffffa94d,0xffb197fc};
    private static final Map<String,int[]> FACE=new HashMap<>();
    static {FACE.put("A",new int[]{0xff2f9e44,0xffffffff});FACE.put("B",new int[]{0xffe03131,0xffffffff});FACE.put("X",new int[]{0xff1c7ed6,0xffffffff});FACE.put("Y",new int[]{0xfff59f00,0xff1a1a1a});}

    private CpInput input;
    private CpHudState state=CpHudState.EMPTY;
    private final Paint fill=new Paint(Paint.ANTI_ALIAS_FLAG),stroke=new Paint(Paint.ANTI_ALIAS_FLAG),icon=new Paint(Paint.ANTI_ALIAS_FLAG),text=new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Map<String,Path> paths=new HashMap<>();
    private final Map<String,Shader> shaders=new HashMap<>();
    /** The game's pictures by key (CpIconStore), for the session shown. */
    private final Map<String,Bitmap> pictures=new HashMap<>();
    private final Paint picture=new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Path clip=new Path();
    private final RectF rect=new RectF();
    private final Path wedge=new Path();
    private final DashPathEffect dashes=new DashPathEffect(new float[]{6,5},0);
    private float s=1,ox,oy;
    /** The game's window colours (Common/entity/gametypes.h), the villain's a little lighter so it reads on dark. */
    static final int HERO_COLOR=0xff3399ff,VILLAIN_COLOR=0xffd23c3c,PRAETORIAN_COLOR=0xff9a9aa6;
    /** The side last named by the game: the colour stays while a zone loads and the state says nothing. */
    private int side;

    // ---- arrange mode (CpHudEditor) --------------------------------------------------------------
    interface EditListener {
        /** A second tap on the block that is chosen: the editor shows its menu. */
        void blockTapped(String button,int set);
        /** 14.0.6: a second tap on the slice of the ring being arranged: the editor shows its menu. */
        void sliceTapped(String ring,int index);
        /** The draft changed by a drag (an exchange, a power dropped, the HUD moved). */
        void draftChanged();
    }
    /** A block or a power in the row, where it was last drawn (view pixels). */
    private static final class Spot {
        final String button,power,key,set;final float cx,cy,r;
        /** 14.0.6: a bubble of the list carries this action id ("power:NAME" for a power); a slice of the ring being arranged has its index. */
        String action;int slice=-1;
        Spot(String button,String power,String key,String set,float cx,float cy,float r){this.button=button;this.power=power;this.key=key;this.set=set;this.cx=cx;this.cy=cy;this.r=r;}
        Spot action(String id){action=id;return this;}
        Spot slice(int index){slice=index;return this;}
    }
    private CpScheme.Draft draft;
    private CpScheme editScheme;
    private EditListener editListener;
    private int editSet,palettePage,palettePages=1,palettePerRow=1;
    /** 14.0.5: the arranger shows up to this many rows of the hero's powers at a time. */
    static final int PALETTE_ROWS=3;
    /** 14.0.4: the arranger shows the page with the first row of this power set (the game's name for it). */
    public void showPowerSet(String set){palettePage=state.powerPageOf(set,palettePerRow,PALETTE_ROWS);invalidate();}
    /**
     * 14.0.5 (owner, 2026-12-09: "tapping on a power or existing control puts a message showing what the
     * power name or action is"): what was tapped last, in words, shown in place of the hint line; the block
     * that is chosen (a second tap on it opens its menu).
     */
    private String editInfo;
    private String chosenButton;
    /**
     * 14.0.6 (owner, 2026-12-12: "similar to the power sets, to have those actions as bubbles that can be
     * dragged and dropped, and the ability to edit the radial menus easily"): the list shows the actions
     * (by their group) instead of the hero's powers; a ring is arranged in place of the buttons (its id,
     * else null) and which of its slices is chosen.
     */
    private boolean paletteActions;
    private String editRing;
    private int chosenSlice=-1;
    void showActions(boolean actions){paletteActions=actions;palettePage=0;invalidate();}
    boolean showsActions(){return paletteActions;}
    void setEditRing(String ring){editRing=ring!=null&&CpAction.RINGS.contains(ring)?ring:null;chosenSlice=-1;chosenButton=null;editInfo=null;dragFrom=null;dragOver=null;dragging=false;invalidate();}
    String editRing(){return editRing;}
    int chosenSlice(){return chosenSlice;}
    /** The actions as rows of the list: a row holds one group, {label, "", group, id} each. */
    static List<List<String[]>> actionRows(int perRow){
        Map<String,List<String[]>> groups=new LinkedHashMap<>();
        for(CpAction action:CpAction.catalog()){
            List<String[]> list=groups.get(action.group);
            if(list==null)groups.put(action.group,list=new ArrayList<>());
            list.add(new String[]{action.label,"",action.group,action.id});
        }
        List<List<String[]>> rows=new ArrayList<>();int size=Math.max(1,perRow);
        for(List<String[]> list:groups.values())for(int from=0;from<list.size();from+=size)rows.add(new ArrayList<>(list.subList(from,Math.min(list.size(),from+size))));
        return rows;
    }
    /** A slice in words; a power by name the hero in the world does not have is said so. */
    String describeSlice(CpScheme scheme,String ring,int index){
        CpAction action=CpAction.find(scheme.slice(ring,index));
        String out=CpAction.RING_NAMES.get(ring)+" ring · slice "+(index+1)+": "+(action==null?"empty":action.label);
        if(action!=null&&action.powerName()!=null&&!state.powers().isEmpty()){
            boolean has=false;for(String[] power:state.powers())has|=power[0].equalsIgnoreCase(action.powerName());
            if(!has)out+=" · this hero does not have it";
        }
        return out;
    }
    String editInfo(){return editInfo;}
    String chosenButton(){return chosenButton;}
    /** A block in words: what it does with no trigger and with each trigger set. */
    static String describe(CpScheme scheme,String button,int shown){
        StringBuilder out=new StringBuilder(CpInput.buttonLabel(button)).append(" · ");
        for(int set=0;set<CpScheme.SETS.size();set++){
            CpAction action=CpAction.find(scheme.action(button,set));
            if(set>0)out.append("   ");
            out.append(set==shown?"[":"").append(set==0?"alone":CpScheme.setLabel(set)).append(": ").append(action==null?"nothing":action.label).append(set==shown?"]":"");
        }
        return out.toString();
    }
    private final List<Spot> blocks=new ArrayList<>(),palette=new ArrayList<>();
    private Spot dragFrom,dragOver;
    private float downX,downY,dragX,dragY,moveFromX,moveFromY;
    private boolean dragging,movingHud;
    private float pageLeftX,pageRightX,pageY,pageR;

    boolean editing(){return draft!=null;}
    void beginEdit(CpScheme.Draft next,EditListener listener){
        draft=next;editListener=listener;editSet=0;palettePage=0;editInfo=null;chosenButton=null;paletteActions=false;editRing=null;chosenSlice=-1;dragFrom=null;dragOver=null;dragging=false;movingHud=false;
        setClickable(true);rebuildEdit();
    }
    void endEdit(){draft=null;editScheme=null;editListener=null;editInfo=null;chosenButton=null;editRing=null;chosenSlice=-1;blocks.clear();palette.clear();setClickable(false);invalidate();}
    void setEditSet(int set){editSet=Math.max(0,Math.min(3,set));if(chosenButton!=null&&editScheme!=null)editInfo=describe(editScheme,chosenButton,editSet);invalidate();}
    int editSet(){return editSet;}
    /** After the editor changed the draft (a menu choice, size, opacity, colours). */
    void rebuildEdit(){
        if(draft==null)return;
        try{editScheme=draft.build();}catch(RuntimeException refused){/* the last good one stays shown */}
        invalidate();
    }
    private Spot spotAt(List<Spot> spots,float x,float y){
        Spot best=null;float bestDistance=Float.MAX_VALUE;
        for(Spot spot:spots){
            float d=(float)Math.hypot(x-spot.cx,y-spot.cy);
            if(d<=spot.r*1.25f&&d<bestDistance){best=spot;bestDistance=d;}
        }
        return best;
    }
    @Override public boolean onTouchEvent(MotionEvent event){
        if(draft==null)return false;
        float x=event.getX(),y=event.getY();
        switch(event.getActionMasked()){
            case MotionEvent.ACTION_DOWN:
                downX=x;downY=y;dragX=x;dragY=y;dragging=false;movingHud=false;dragOver=null;
                dragFrom=spotAt(palette,x,y);
                if(dragFrom==null)dragFrom=spotAt(blocks,x,y);
                moveFromX=draft.x;moveFromY=draft.y;
                return true;
            case MotionEvent.ACTION_MOVE:
                dragX=x;dragY=y;
                if(!dragging&&!movingHud&&Math.hypot(x-downX,y-downY)>ViewConfiguration.get(getContext()).getScaledTouchSlop()){
                    if(dragFrom!=null)dragging=true;else if(editRing==null)movingHud=true;
                }
                if(dragging)dragOver=spotAt(blocks,x,y);
                if(movingHud&&getWidth()>0&&getHeight()>0){
                    draft.place(moveFromX+(x-downX)/getWidth(),moveFromY+(y-downY)/getHeight());
                    rebuildEdit();
                }
                invalidate();return true;
            case MotionEvent.ACTION_UP:
                if(dragging&&editRing!=null){
                    // 14.0.6: a ring is arranged. A bubble of the list onto a slice sets it; a slice onto
                    // another exchanges them; a slice let go beside the ring is emptied.
                    Spot target=spotAt(blocks,x,y);
                    List<String> slices=draft.rings.get(editRing);
                    String refused=null;
                    if(dragFrom!=null&&dragFrom.action!=null&&target!=null){
                        CpAction carried=CpAction.find(dragFrom.action);
                        if(carried==null)refused="This name cannot be used in a bind";
                        else if(carried.kind==CpAction.Kind.RING)refused="A ring cannot open another ring";
                        else{slices.set(target.slice,dragFrom.action);chosenSlice=target.slice;}
                    }else if(dragFrom!=null&&dragFrom.slice>=0){
                        if(target==null){slices.set(dragFrom.slice,null);chosenSlice=dragFrom.slice;}
                        else if(target.slice!=dragFrom.slice){String other=slices.get(target.slice);slices.set(target.slice,slices.get(dragFrom.slice));slices.set(dragFrom.slice,other);chosenSlice=target.slice;}
                    }
                    rebuildEdit();if(editListener!=null)editListener.draftChanged();
                    if(refused!=null)editInfo=refused;
                    else if(chosenSlice>=0&&editScheme!=null)editInfo=describeSlice(editScheme,editRing,chosenSlice);
                }else if(dragging){
                    Spot target=spotAt(blocks,x,y);
                    if(target!=null&&dragFrom!=null){
                        if(dragFrom.action!=null)draft.buttons.get(target.button).set(editSet,dragFrom.action);
                        else if(!target.button.equals(dragFrom.button))draft.swap(dragFrom.button,editSet,target.button,editSet);
                        rebuildEdit();if(editListener!=null)editListener.draftChanged();
                        // What the block does now, in words.
                        chosenButton=target.button;if(editScheme!=null)editInfo=describe(editScheme,target.button,editSet);
                    }
                }else if(movingHud){if(editListener!=null)editListener.draftChanged();}
                else if(pageR>0&&Math.hypot(x-pageLeftX,y-pageY)<=pageR*1.4f){palettePage=Math.max(0,palettePage-1);}
                else if(pageR>0&&Math.hypot(x-pageRightX,y-pageY)<=pageR*1.4f){palettePage=Math.min(palettePages-1,palettePage+1);}
                else if(dragFrom!=null&&dragFrom.action!=null){
                    // A tap on one of the hero's powers, or on an action, names it.
                    chosenButton=null;chosenSlice=-1;
                    editInfo=dragFrom.power+(dragFrom.set==null||dragFrom.set.isEmpty()?"":" · "+dragFrom.set)+" · drag it onto a "+(editRing==null?"block":"slice");
                }else if(dragFrom!=null&&dragFrom.slice>=0){
                    // The first tap on a slice says what it holds; a tap on the slice that is chosen opens its menu.
                    if(dragFrom.slice==chosenSlice&&editListener!=null)editListener.sliceTapped(editRing,dragFrom.slice);
                    else{chosenSlice=dragFrom.slice;if(editScheme!=null)editInfo=describeSlice(editScheme,editRing,dragFrom.slice);}
                }else if(dragFrom!=null&&dragFrom.button!=null){
                    // The first tap on a block says what it does; a tap on the block that is chosen opens its menu.
                    if(dragFrom.button.equals(chosenButton)&&editListener!=null)editListener.blockTapped(dragFrom.button,editSet);
                    else{chosenButton=dragFrom.button;if(editScheme!=null)editInfo=describe(editScheme,dragFrom.button,editSet);}
                }else{chosenButton=null;chosenSlice=-1;editInfo=null;}
                dragFrom=null;dragOver=null;dragging=false;movingHud=false;invalidate();return true;
            case MotionEvent.ACTION_CANCEL:
                if(movingHud){draft.place(moveFromX,moveFromY);rebuildEdit();}
                dragFrom=null;dragOver=null;dragging=false;movingHud=false;invalidate();return true;
            default:return true;
        }
    }
    /** The colour of the hero's side: the scheme's choice, else what the game says, else the last it said. */
    private int themeColor(CpScheme scheme){
        if(state.sideKnown)side=state.side;
        int shown="hero".equals(scheme.theme)?0:"villain".equals(scheme.theme)?1:side;
        return shown==1?VILLAIN_COLOR:shown==2?PRAETORIAN_COLOR:HERO_COLOR;
    }

    CpHudView(Context context){
        super(context);
        setWillNotDraw(false);setClickable(false);setFocusable(false);
        setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS);
        stroke.setStyle(Paint.Style.STROKE);picture.setFilterBitmap(true);
        icon.setStyle(Paint.Style.STROKE);icon.setStrokeCap(Paint.Cap.ROUND);icon.setStrokeJoin(Paint.Join.ROUND);icon.setColor(Color.WHITE);
        text.setTextAlign(Paint.Align.CENTER);text.setTypeface(Typeface.create(Typeface.DEFAULT,Typeface.BOLD));
    }
    void bind(CpInput input){this.input=input;invalidate();}
    void setState(CpHudState next){state=next==null?CpHudState.EMPTY:next;invalidate();}
    boolean hasPicture(String key){return pictures.containsKey(key);}
    int pictureCount(){return pictures.size();}
    /** A picture the game wrote: kept as a bitmap until the session changes. */
    void setPicture(String key,CpIconStore.Icon icon){
        if(key==null||icon==null)return;
        pictures.put(key,Bitmap.createBitmap(icon.argb,icon.width,icon.height,Bitmap.Config.ARGB_8888));
        invalidate();
    }
    void clearPictures(){if(pictures.isEmpty())return;pictures.clear();invalidate();}
    /** The game's picture for an action, when the state names one and it has been read. */
    private Bitmap picture(CpAction action){
        String key=state.icon(action);
        return key==null?null:pictures.get(key);
    }
    /** A picture inside the round slot: a dark disc under it (the pictures have clear corners), clipped to the circle. */
    private void drawPicture(Canvas canvas,Bitmap bitmap,float cx,float cy,float radius,int alpha){
        fill.setShader(null);fill.setStyle(Paint.Style.FILL);fill.setColor(0xff12151b);fill.setAlpha(alpha);
        canvas.drawCircle(cx,cy,radius,fill);
        clip.reset();clip.addCircle(cx,cy,radius,Path.Direction.CW);
        canvas.save();canvas.clipPath(clip);
        rect.set(cx-radius,cy-radius,cx+radius,cy+radius);
        picture.setAlpha(alpha);
        canvas.drawBitmap(bitmap,(Rect)null,rect,picture);
        canvas.restore();
    }

    @Override protected void onSizeChanged(int w,int h,int oldW,int oldH){super.onSizeChanged(w,h,oldW,oldH);shaders.clear();}
    private float X(float x){return ox+(x-640)*s;}
    private float Y(float y){return oy-(720-y)*s;}

    @Override protected void onDraw(Canvas canvas){
        boolean edit=draft!=null&&editScheme!=null;
        if(input==null||!edit&&!input.active())return;
        CpScheme scheme=edit?editScheme:input.scheme();
        float base=Math.min(getWidth()/1280f,getHeight()/720f)*scheme.scale;
        if(base!=s)shaders.clear();
        s=base;
        // The HUD's place: bottom centre, shifted by the scheme, and never off the view.
        float halfWidth=Math.min(456*s,getWidth()/2f),height=Math.min(250*s,getHeight());
        ox=Math.max(halfWidth,Math.min(getWidth()-halfWidth,getWidth()/2f+scheme.x*getWidth()));
        oy=Math.max(height,Math.min(getHeight(),getHeight()+scheme.y*getHeight()));
        theme=themeColor(scheme);
        if(edit){drawEdit(canvas,scheme);return;}
        if(input.menus()){
            // A full-screen menu of the game: no binds there, so only say what the buttons are.
            banner(canvas,"Menus · A click · B back · X Enter · Y keyboard · D-pad arrows",0xffe9edf3);
            return;
        }
        int set=input.set();
        boolean animating=false;
        panel(canvas);
        for(Object[] c:CLUSTERS)animating|=cluster(canvas,scheme,(String)c[0],(Integer)c[1],(Integer)c[2],(Character)c[3],set);
        for(String[] small:SMALL)animating|=small(canvas,scheme,small[0],Integer.parseInt(small[1]),set);
        trigger(canvas,"L2","LT",498,set==1||set==3);trigger(canvas,"R2","RT",782,set==2||set==3);
        banner(canvas,set);
        if(input.ring()!=null)ring(canvas,scheme,input.ring());
        if(animating)postInvalidateOnAnimation();
    }

    private int theme=HERO_COLOR;
    /** The plate under the HUD, in the colour of the hero's side, like a tray window of the game. */
    private void panel(Canvas canvas){
        rect.set(X(186),Y(468),X(1094),Y(718));
        fill.setShader(null);fill.setStyle(Paint.Style.FILL);
        fill.setColor(mix(theme,0xff000000,.86f));fill.setAlpha(150);canvas.drawRoundRect(rect,24*s,24*s,fill);
        stroke.setPathEffect(null);stroke.setStrokeWidth(2*s);stroke.setColor(theme);stroke.setAlpha(215);canvas.drawRoundRect(rect,24*s,24*s,stroke);
        rect.inset(4*s,4*s);
        stroke.setStrokeWidth(1*s);stroke.setColor(mix(theme,0xffffffff,.45f));stroke.setAlpha(70);canvas.drawRoundRect(rect,20*s,20*s,stroke);
        stroke.setAlpha(255);
    }
    /** Arrange mode: the set chosen in the editor on the big icons, the hero's powers in a row, what is dragged. */
    private void drawEdit(Canvas canvas,CpScheme scheme){
        fill.setShader(null);fill.setStyle(Paint.Style.FILL);fill.setColor(0x73000000);canvas.drawRect(0,0,getWidth(),getHeight(),fill);
        float unit=Math.min(getWidth()/1280f,getHeight()/720f);
        text.setTextAlign(Paint.Align.CENTER);text.setColor(0xffe9edf3);text.setTextSize(15*unit);text.setShadowLayer(2*unit,0,unit,0xff000000);
        if(editInfo==null)canvas.drawText(editRing!=null?"Drag a power or an action onto a slice · tap a slice for its name, again for its menu · drag a slice out to empty it":"Tap a power or a block for its name · tap the block again for its menu · drag a block onto another to exchange them · drag anywhere else to move the HUD",getWidth()/2f,112*unit,text);
        // The hero's powers, as the game lists them (none without a hero in the world), or the actions (14.0.6).
        palette.clear();pageR=0;
        List<String[]> powers=state.powers();
        if(paletteActions||!powers.isEmpty()){
            float r=24*unit,step=58*unit,left=84*unit,usable=getWidth()-2*left,rowStep=70*unit;
            int perPage=Math.max(1,(int)(usable/step));
            // 14.0.4: a row holds powers of one power set. 14.0.5: up to PALETTE_ROWS rows at a time, each
            // under its set's name; the arrows go through the pages, and the arranger's "Power set" button
            // jumps to the page of a set (showPowerSet). 14.0.6: the same for the actions, a group a row.
            palettePerRow=perPage;
            List<List<List<String[]>>> pages;
            if(paletteActions){
                List<List<String[]>> rows=actionRows(perPage);
                pages=new ArrayList<>();
                for(int from=0;from<rows.size();from+=PALETTE_ROWS)pages.add(new ArrayList<>(rows.subList(from,Math.min(rows.size(),from+PALETTE_ROWS))));
            }else pages=state.powerPages(perPage,PALETTE_ROWS);
            palettePages=Math.max(1,pages.size());
            if(palettePage>=palettePages)palettePage=palettePages-1;
            List<List<String[]>> shown=pages.get(palettePage);
            float first=176*unit;
            for(int line=0;line<shown.size();line++){
                List<String[]> row=shown.get(line);
                String setName=row.get(0)[2];
                float y=first+line*rowStep,start=getWidth()/2f-(row.size()-1)*step/2f;
                text.setTextSize(13*unit);text.setColor(0xffc9d1dc);
                canvas.drawText(setName.isEmpty()?"This hero's powers":setName,getWidth()/2f,y-32*unit,text);
                text.setTextSize(15*unit);text.setColor(0xffe9edf3);
                for(int n=0;n<row.size();n++){
                    String[] power=row.get(n);float cx=start+n*step;
                    if(paletteActions){
                        slot(canvas,power[3],cx,y,r/s,0x99ffffff,2,1f,false,r/s);
                        palette.add(new Spot(null,power[0],power[1],setName,cx,y,r).action(power[3]));
                        continue;
                    }
                    Bitmap own=pictures.get(power[1]);
                    if(own!=null)drawPicture(canvas,own,cx,y,r,255);
                    else{fill.setColor(CpAction.POWER);canvas.drawCircle(cx,y,r,fill);
                        text.setTextSize(r*.8f);canvas.drawText(power[0].substring(0,1).toUpperCase(Locale.ROOT),cx,y+r*.28f,text);text.setTextSize(15*unit);}
                    stroke.setPathEffect(null);stroke.setStrokeWidth(2*unit);stroke.setColor(0x99ffffff);canvas.drawCircle(cx,y,r,stroke);
                    palette.add(new Spot(null,power[0],power[1],setName,cx,y,r).action("power:"+power[0]));
                }
            }
            text.setTextSize(15*unit);text.setColor(0xffe9edf3);
            if(palettePages>1){
                pageR=18*unit;pageLeftX=40*unit;pageRightX=getWidth()-40*unit;pageY=first+(shown.size()-1)*rowStep/2f;
                for(int arrow=0;arrow<2;arrow++){
                    float cx=arrow==0?pageLeftX:pageRightX;
                    fill.setShader(null);fill.setColor(0xd90a0d14);canvas.drawCircle(cx,pageY,pageR,fill);stroke.setColor(0xff8b95a5);canvas.drawCircle(cx,pageY,pageR,stroke);
                    text.setTextSize(22*unit);canvas.drawText(arrow==0?"<":">",cx,pageY+7*unit,text);text.setTextSize(15*unit);
                }
                text.setTextSize(12*unit);canvas.drawText((palettePage+1)+" of "+palettePages,pageRightX,pageY+pageR+16*unit,text);text.setTextSize(15*unit);
            }
        }else canvas.drawText("With a hero in the world, that hero's powers are listed here to drag onto a block",getWidth()/2f,138*unit,text);
        if(editInfo!=null){
            // What was tapped, in a plate where the hint line is.
            text.setTextSize(16*unit);
            float w=Math.min(getWidth()-24*unit,text.measureText(editInfo)+32*unit);
            rect.set(getWidth()/2f-w/2,92*unit,getWidth()/2f+w/2,124*unit);
            text.clearShadowLayer();
            fill.setShader(null);fill.setStyle(Paint.Style.FILL);fill.setColor(0xf008090f);canvas.drawRoundRect(rect,14*unit,14*unit,fill);
            stroke.setPathEffect(null);stroke.setStrokeWidth(1.5f*unit);stroke.setColor(0xffe0b85a);canvas.drawRoundRect(rect,14*unit,14*unit,stroke);
            text.setColor(0xffffffff);canvas.drawText(editInfo,getWidth()/2f,114*unit,text);
            text.setTextSize(15*unit);text.setColor(0xffe9edf3);
        }
        text.clearShadowLayer();
        if(editRing!=null){editRingDraw(canvas,scheme,unit);return;}
        panel(canvas);
        blocks.clear();
        for(Object[] c:CLUSTERS){
            String b=(String)c[0];float cx=X((Integer)c[1]),cy=Y((Integer)c[2]);
            boolean over=dragOver!=null&&b.equals(dragOver.button)||!dragging&&b.equals(chosenButton),from=dragging&&dragFrom!=null&&b.equals(dragFrom.button);
            slot(canvas,scheme.action(b,editSet),cx,cy,30,over?0xffffffff:editSet>0?SET_COLORS[editSet]:mix(theme,0xffffffff,.55f),over?5:3,from?.35f:1f,over,30);
            glyph(canvas,b,cx,Y((Integer)c[2]+((Character)c[3]=='U'?28:-32)),24);
            blocks.add(new Spot(b,null,null,null,cx,cy,30*s));
        }
        for(String[] small:SMALL){
            String b=small[0];float cx=X(Integer.parseInt(small[1])),cy=Y(684);
            boolean over=dragOver!=null&&b.equals(dragOver.button)||!dragging&&b.equals(chosenButton),from=dragging&&dragFrom!=null&&b.equals(dragFrom.button);
            slot(canvas,scheme.action(b,editSet),cx,cy,15,over?0xffffffff:SET_COLORS[editSet],over?4:2,from?.35f:.95f,over,16);
            glyph(canvas,b,cx,Y(707),14);
            blocks.add(new Spot(b,null,null,null,cx,cy,22*s));
        }
        trigger(canvas,"L2","LT",498,editSet==1||editSet==3);trigger(canvas,"R2","RT",782,editSet==2||editSet==3);
        banner(canvas,"Arranging: "+(editSet==0?"no trigger held":"hold "+CpScheme.setLabel(editSet)),editSet==0?mix(theme,0xffffffff,.55f):SET_COLORS[editSet]);
        if(dragging&&dragFrom!=null){
            // What is carried, under the finger.
            if(dragFrom.action!=null&&dragFrom.key.isEmpty())slot(canvas,dragFrom.action,dragX,dragY,30,0xffffffff,3,.9f,true,30);
            else if(dragFrom.power!=null){
                Bitmap own=pictures.get(dragFrom.key);
                if(own!=null)drawPicture(canvas,own,dragX,dragY,30*s,230);
                else{fill.setShader(null);fill.setColor(CpAction.POWER);fill.setAlpha(230);canvas.drawCircle(dragX,dragY,30*s,fill);fill.setAlpha(255);}
            }else slot(canvas,scheme.action(dragFrom.button,editSet),dragX,dragY,30,0xffffffff,3,.9f,true,30);
        }
    }

    // ---- clusters ----------------------------------------------------------------------------
    /** Returns true while the press flash is showing. */
    private boolean cluster(Canvas canvas,CpScheme scheme,String b,int x,int y,char dir,int set){
        boolean swap=scheme.swap;int shown=swap?set:0;
        int[][] offsets=PETALS.get(dir);
        for(int i=0;i<3;i++){
            int petalSet=i+1;boolean on=set==petalSet;
            float alpha=scheme.petals?(set==0?.85f:on?1f:.25f):0f;
            if(alpha==0)continue;
            float r=20*(on?(swap?1.06f:1.22f):1f);
            slot(canvas,scheme.action(b,petalSet),X(x+offsets[i][0]),Y(y+offsets[i][1]),r,SET_COLORS[petalSet],2,alpha,on,20);
        }
        boolean flash=input.flashing(b);
        String id=scheme.action(b,shown);
        if(shown==0&&input.pointerAwake()&&(b.equals("A")||b.equals("B")))id=b.equals("A")?"native:MouseLeft":"native:Escape";
        float r=30*(flash?.88f:1f);
        slot(canvas,id,X(x),Y(y),r,shown>0?SET_COLORS[shown]:mix(theme,0xffffffff,.55f),3,!swap&&set>0?.42f:1f,false,30);
        glyph(canvas,b,X(x),Y(y+(dir=='U'?28:-32)),24);
        return flash;
    }
    private boolean small(Canvas canvas,CpScheme scheme,String b,int x,int set){
        boolean flash=input.flashing(b);
        slot(canvas,scheme.action(b,set),X(x),Y(684),15*(flash?.88f:1f),SET_COLORS[set],2,set>0&&scheme.action(b,set)==null?.4f:.95f,false,16);
        glyph(canvas,b,X(x),Y(707),14);
        return flash;
    }
    /** One round icon: action colour gradient, white stroke icon (or tray initials), rim, and the game's state. */
    private void slot(Canvas canvas,String id,float cx,float cy,float r,int rim,float rimWidth,float alpha,boolean glow,float iconBox){
        CpAction action=CpAction.find(id);
        int a=Math.round(alpha*255);
        fill.setShader(null);fill.setStyle(Paint.Style.FILL);
        if(glow){fill.setColor(rim);fill.setAlpha(Math.round(alpha*90));canvas.drawCircle(cx,cy,(r+7)*s,fill);}
        fill.setColor(0xbf000000);fill.setAlpha(Math.round(alpha*150));canvas.drawCircle(cx,cy+3*s,r*s,fill);  // drop shadow
        if(action==null){fill.setColor(0xff12151b);fill.setAlpha(a);canvas.drawCircle(cx,cy,r*s,fill);}
        else{
            int[] where=state.locate(action);
            Bitmap own=picture(action);
            String label=action.trayKind()>=0||where!=null&&"star".equals(action.icon)?trayLabel(action,where):null;
            if(own!=null)drawPicture(canvas,own,cx,cy,r*s,a);        // the game's own picture says what the slot holds
            else{
                fill.setShader(gradient(action.color,r*s));fill.setAlpha(a);
                canvas.save();canvas.translate(cx,cy);canvas.drawCircle(0,0,r*s,fill);canvas.restore();
                fill.setShader(null);
                if(label!=null){
                    text.setColor(Color.WHITE);text.setAlpha(a);text.setTextSize(r*s*(label.length()>1?.78f:1f));
                    text.setShadowLayer(2*s,0,s,0xff000000);
                    canvas.drawText(label,cx,cy+text.getTextSize()*.36f,text);text.clearShadowLayer();
                }else{
                    float box=iconBox*s*(r/(iconBox==20?20:iconBox==16?15:30));
                    // The right stick's switch shows the mode it is in: an eye for mouse look, an arrow for the free cursor.
                    String shown=CpAction.LOOK_TOGGLE.equals(action.target)&&action.kind==CpAction.Kind.NATIVE?(input.lookMode()?"look":"cursor"):action.icon;
                    drawIcon(canvas,CpIcons.get(shown),cx,cy,box,iconBox==20?2.2f:2f,0xffffffff,a);
                }
            }
            if(where!=null){
                int ready=state.ready(where[0],where[1]),flags=state.flags(where[0],where[1]);
                if(ready<1000){fill.setColor(0xbd06080c);fill.setAlpha(Math.round(alpha*189));rect.set(cx-r*s,cy-r*s,cx+r*s,cy+r*s);
                    canvas.drawArc(rect,-90,360f*(1000-ready)/1000f,true,fill);}
                if((flags&CpHudState.FLAG_LOW_ENDURANCE)!=0){fill.setColor(0x805a8ae6);fill.setAlpha(Math.round(alpha*128));canvas.drawCircle(cx,cy,r*s,fill);}
                if((flags&CpHudState.FLAG_ACTIVE)!=0){stroke.setColor(0xffffd56b);stroke.setAlpha(a);stroke.setStrokeWidth(2*s);stroke.setPathEffect(dashes);
                    canvas.drawCircle(cx,cy,(r+5)*s,stroke);stroke.setPathEffect(null);}
            }
        }
        stroke.setColor(rim);stroke.setAlpha(a);stroke.setStrokeWidth(rimWidth*s);
        canvas.drawCircle(cx,cy,(r-rimWidth/2)*s,stroke);
    }
    /** Initials of the power in a tray slot (the HUD state's name), else the slot number. */
    private String trayLabel(CpAction action,int[] where){
        String name=where==null?null:state.name(where[0],where[1]);
        if(name==null)return action.trayKind()>=0?String.valueOf(action.traySlot()%10):null;
        StringBuilder initials=new StringBuilder();
        for(String word:name.split(" "))if(!word.isEmpty()&&Character.isLetterOrDigit(word.charAt(0))&&initials.length()<2)initials.append(Character.toUpperCase(word.charAt(0)));
        return initials.length()==0?String.valueOf(action.traySlot()%10):initials.toString();
    }
    private Shader gradient(int color,float radius){
        String key=color+"/"+radius;Shader cached=shaders.get(key);
        if(cached!=null)return cached;
        // The mockup's iconBg: lighter at 35%/30%, the colour at 58%, darker at the rim.
        Shader shader=new RadialGradient(-.3f*radius,-.4f*radius,1.6f*radius,new int[]{mix(color,0xffffffff,.3f),color,mix(color,0xff000000,.5f)},
                new float[]{0f,.58f,1f},Shader.TileMode.CLAMP);
        shaders.put(key,shader);return shader;
    }
    static int mix(int a,int b,float t){
        return Color.argb(255,Math.round(Color.red(a)+(Color.red(b)-Color.red(a))*t),Math.round(Color.green(a)+(Color.green(b)-Color.green(a))*t),Math.round(Color.blue(a)+(Color.blue(b)-Color.blue(a))*t));
    }
    private Path path(String data){
        Path cached=paths.get(data);
        if(cached!=null)return cached;
        final Path p=new Path();
        CpSvgPath.parse(data,new CpSvgPath.Builder(){
            @Override public void moveTo(float x,float y){p.moveTo(x,y);}
            @Override public void lineTo(float x,float y){p.lineTo(x,y);}
            @Override public void cubicTo(float x1,float y1,float x2,float y2,float x,float y){p.cubicTo(x1,y1,x2,y2,x,y);}
            @Override public void close(){p.close();}
        });
        paths.put(data,p);return p;
    }
    /** A 24x24 stroke icon centred on cx, cy in a box of the given size. */
    private void drawIcon(Canvas canvas,String data,float cx,float cy,float box,float width,int color,int alpha){
        icon.setColor(color);icon.setAlpha(alpha);icon.setStrokeWidth(width);
        canvas.save();canvas.translate(cx-box/2,cy-box/2);canvas.scale(box/24f,box/24f);canvas.drawPath(path(data),icon);canvas.restore();
    }
    /** The mockup's button glyph: coloured face buttons, D-pad chevrons, pills for the rest. */
    private void glyph(Canvas canvas,String b,float cx,float cy,float size){
        float g=size*s;
        String chevron=CpIcons.CHEVRONS.get(b);int[] face=FACE.get(b);
        fill.setShader(null);fill.setStyle(Paint.Style.FILL);
        stroke.setPathEffect(null);stroke.setStrokeWidth(1.5f*s);
        if(chevron!=null||face!=null){
            fill.setColor(face!=null?face[0]:0xff1d222b);canvas.drawCircle(cx,cy,g/2,fill);
            stroke.setColor(face!=null?0x59ffffff:0xff8b95a5);canvas.drawCircle(cx,cy,g/2,stroke);
            if(chevron!=null)drawIcon(canvas,chevron,cx,cy,g*.72f,3f,0xffe9edf3,255);
            else{text.setColor(face[1]);text.setTextSize(g*.58f);canvas.drawText(b,cx,cy+g*.21f,text);}
            return;
        }
        String label=b.equals("L1")?"LB":b.equals("R1")?"RB":b.equals("Select")?"VIEW":b;
        float w=g*(label.length()>2?2f:1.4f);
        rect.set(cx-w/2,cy-g/2,cx+w/2,cy+g/2);
        fill.setColor(0xff1d222b);canvas.drawRoundRect(rect,g*.3f,g*.3f,fill);
        stroke.setColor(0xff8b95a5);canvas.drawRoundRect(rect,g*.3f,g*.3f,stroke);
        text.setColor(0xffe9edf3);text.setTextSize(g*.46f);canvas.drawText(label,cx,cy+g*.17f,text);
    }
    private void trigger(Canvas canvas,String source,String label,int x,boolean on){
        int color=SET_COLORS[label.equals("LT")?1:2];
        rect.set(X(x-31),Y(624),X(x+31),Y(658));
        fill.setShader(null);fill.setStyle(Paint.Style.FILL);
        fill.setColor(on?color:0xd90a0d14);canvas.drawRoundRect(rect,12*s,12*s,fill);
        stroke.setPathEffect(null);stroke.setStrokeWidth(2*s);stroke.setColor(on?color:mix(color,0xff000000,.45f));canvas.drawRoundRect(rect,12*s,12*s,stroke);
        text.setColor(on?0xff0b0d12:color);text.setTextSize(16*s);canvas.drawText(label,X(x),Y(647),text);
    }
    private void banner(Canvas canvas,int set){
        CpInput.Ring ring=input.ring();
        String label;int color;
        if(!input.hint().isEmpty()){label=input.hint();color=0xffaab3c2;}
        else if(ring!=null){label=ring.sticky?"A uses · B closes":"Point · release to use · B cancels";color=0xffe0b85a;}
        else if(set==0&&input.pointerAwake()){label="Cursor · A clicks · B closes";color=0xffe9edf3;}
        else{label=set==0?(input.lookMode()?"Mouse look":"Free cursor")+" · hold LT or RT for more":CpScheme.setLabel(set)+" set";color=set==0?mix(theme,0xffffffff,.55f):SET_COLORS[set];}
        banner(canvas,label,color);
    }
    private void banner(Canvas canvas,String label,int color){
        text.setTextSize(15*s);
        float w=text.measureText(label)+28*s;
        rect.set(X(640)-w/2,Y(494),X(640)+w/2,Y(522));
        fill.setShader(null);fill.setStyle(Paint.Style.FILL);fill.setColor(0xd908090f);canvas.drawRoundRect(rect,14*s,14*s,fill);
        stroke.setPathEffect(null);stroke.setStrokeWidth(1*s);stroke.setColor(color);canvas.drawRoundRect(rect,14*s,14*s,stroke);
        text.setColor(color);canvas.drawText(label,X(640),Y(513),text);
    }

    /** 14.0.6: the ring being arranged, in the lower half where the buttons are otherwise: eight slices to drop on. */
    private void editRingDraw(Canvas canvas,CpScheme scheme,float unit){
        float cx=getWidth()/2f,cy=Math.max(getHeight()*.72f,getHeight()-150*unit),reach=104*unit,r=27*unit;
        blocks.clear();
        fill.setShader(null);fill.setStyle(Paint.Style.FILL);fill.setColor(0xe60a0d14);canvas.drawCircle(cx,cy,reach+r+14*unit,fill);
        stroke.setPathEffect(null);stroke.setStrokeWidth(2*unit);stroke.setColor(0xff8a7440);canvas.drawCircle(cx,cy,reach+r+14*unit,stroke);
        for(int i=0;i<CpScheme.RING_SIZE;i++){
            double angle=Math.toRadians(-90+i*45);
            float x=cx+(float)(reach*Math.cos(angle)),y=cy+(float)(reach*Math.sin(angle));
            boolean over=dragOver!=null&&dragOver.slice==i||!dragging&&chosenSlice==i,from=dragging&&dragFrom!=null&&dragFrom.slice==i;
            slot(canvas,scheme.slice(editRing,i),x,y,r/s,over?0xffffffff:0xffe0b85a,over?5:3,from?.35f:1f,over,r/s);
            blocks.add(new Spot(null,null,null,null,x,y,r).slice(i));
        }
        text.setColor(0xffc9b27a);text.setTextSize(14*unit);canvas.drawText(CpAction.RING_NAMES.get(editRing).toUpperCase(Locale.ROOT)+" RING",cx,cy-6*unit,text);
        text.setColor(0xff9aa5b4);text.setTextSize(11*unit);canvas.drawText("drag onto a slice",cx,cy+12*unit,text);canvas.drawText("drag a slice out to empty it",cx,cy+28*unit,text);
        text.setTextSize(15*unit);text.setColor(0xffe9edf3);
        if(dragging&&dragFrom!=null){
            if(dragFrom.slice>=0)slot(canvas,scheme.slice(editRing,dragFrom.slice),dragX,dragY,r/s,0xffffffff,3,.9f,true,r/s);
            else if(dragFrom.action!=null&&dragFrom.key.isEmpty())slot(canvas,dragFrom.action,dragX,dragY,r/s,0xffffffff,3,.9f,true,r/s);
            else if(dragFrom.power!=null){
                Bitmap own=pictures.get(dragFrom.key);
                if(own!=null)drawPicture(canvas,own,dragX,dragY,r,230);
                else{fill.setShader(null);fill.setColor(CpAction.POWER);fill.setAlpha(230);canvas.drawCircle(dragX,dragY,r,fill);fill.setAlpha(255);}
            }
        }
    }

    // ---- ring --------------------------------------------------------------------------------
    private void ring(Canvas canvas,CpScheme scheme,CpInput.Ring ring){
        // The ring opens at the middle of the game whatever the HUD's place (14.0.1: the HUD can be moved).
        float cx=getWidth()/2f,cy=getHeight()*.42f;
        fill.setShader(new RadialGradient(cx,cy,180*s,new int[]{0xf0080a10,0xf0080a10,0xe60e111a,0xe60e111a,0x00080a10},
                new float[]{0f,.35f,.36f,.70f,.71f},Shader.TileMode.CLAMP));
        fill.setStyle(Paint.Style.FILL);canvas.drawCircle(cx,cy,180*s,fill);fill.setShader(null);
        stroke.setPathEffect(null);stroke.setColor(0xff8a7440);stroke.setStrokeWidth(2*s);canvas.drawCircle(cx,cy,173*s,stroke);
        for(int i=0;i<CpScheme.RING_SIZE;i++){
            boolean on=i==ring.selected;
            float start=-90+(i-.5f)*45+1.5f,sweep=45-3f;
            wedge.reset();
            rect.set(cx-172*s,cy-172*s,cx+172*s,cy+172*s);wedge.arcTo(rect,start,sweep,true);
            rect.set(cx-64*s,cy-64*s,cx+64*s,cy+64*s);wedge.arcTo(rect,start+sweep,-sweep,false);wedge.close();
            fill.setColor(on?0x6bc9a24a:0x09ffffff);canvas.drawPath(wedge,fill);
            stroke.setStrokeWidth(1.5f*s);stroke.setColor(on?0xffe0b85a:0x14ffffff);canvas.drawPath(wedge,stroke);
        }
        for(int i=0;i<CpScheme.RING_SIZE;i++){
            boolean on=i==ring.selected;
            double angle=Math.toRadians(-90+i*45);
            float x=cx+(float)(118*s*Math.cos(angle)),y=cy+(float)(118*s*Math.sin(angle)),r=25*(on?1.18f:1f);
            CpAction action=CpAction.find(scheme.slice(ring.id,i));
            Bitmap own=action==null?null:picture(action);
            if(action==null){fill.setColor(0xff12151b);canvas.drawCircle(x,y,r*s,fill);}
            else if(own!=null)drawPicture(canvas,own,x,y,r*s,255);
            else{fill.setShader(gradient(action.color,r*s));canvas.save();canvas.translate(x,y);canvas.drawCircle(0,0,r*s,fill);canvas.restore();fill.setShader(null);
                String shown=CpAction.LOOK_TOGGLE.equals(action.target)&&action.kind==CpAction.Kind.NATIVE?(input.lookMode()?"look":"cursor"):action.icon;
                drawIcon(canvas,CpIcons.get(shown),x,y,24*s*(on?1.18f:1f),2f,0xffffffff,255);}
            stroke.setStrokeWidth((on?3:2)*s);stroke.setColor(on?0xffffd56b:0x59ffffff);canvas.drawCircle(x,y,r*s,stroke);
        }
        CpAction selected=ring.selected<0?null:CpAction.find(scheme.slice(ring.id,ring.selected));
        text.setColor(0xffc9b27a);text.setTextSize(13*s);canvas.drawText(CpAction.RING_NAMES.get(ring.id).toUpperCase(Locale.ROOT),cx,cy-24*s,text);
        text.setColor(Color.WHITE);text.setTextSize(20*s);canvas.drawText(selected!=null?shorten(selected.label,14):ring.selected>=0?"Empty":"Point to choose",cx,cy+6*s,text);
        text.setColor(0xff9aa5b4);text.setTextSize(10*s);canvas.drawText(selected!=null&&selected.kind==CpAction.Kind.COMMAND?shorten(selected.target,24):ring.sticky?"A uses · B closes":"release to use",cx,cy+28*s,text);
    }
    private static String shorten(String value,int max){return value.length()<=max?value:value.substring(0,max-1)+"…";}
}
