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
import android.view.View;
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
        if(input==null||!input.active())return;
        CpScheme scheme=input.scheme();
        float base=Math.min(getWidth()/1280f,getHeight()/720f)*scheme.scale;
        if(base!=s)shaders.clear();
        s=base;ox=getWidth()/2f;oy=getHeight();
        if(input.menus()){
            // A full-screen menu of the game: no binds there, so only say what the buttons are.
            banner(canvas,"Menus · A click · B back · X Enter · Y keyboard · D-pad arrows",0xffe9edf3);
            return;
        }
        int set=input.set();
        boolean animating=false;
        for(Object[] c:CLUSTERS)animating|=cluster(canvas,scheme,(String)c[0],(Integer)c[1],(Integer)c[2],(Character)c[3],set);
        for(String[] small:SMALL)animating|=small(canvas,scheme,small[0],Integer.parseInt(small[1]),set);
        trigger(canvas,"L2","LT",498,set==1||set==3);trigger(canvas,"R2","RT",782,set==2||set==3);
        banner(canvas,set);
        if(input.ring()!=null)ring(canvas,scheme,input.ring());
        if(animating)postInvalidateOnAnimation();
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
        slot(canvas,id,X(x),Y(y),r,shown>0?SET_COLORS[shown]:0xffaeb8c6,3,!swap&&set>0?.42f:1f,false,30);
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
        else{label=set==0?(input.lookMode()?"Mouse look":"Free cursor")+" · hold LT or RT for more":CpScheme.setLabel(set)+" set";color=SET_COLORS[set];}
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

    // ---- ring --------------------------------------------------------------------------------
    private void ring(Canvas canvas,CpScheme scheme,CpInput.Ring ring){
        float cx=X(640),cy=Y(300);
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
