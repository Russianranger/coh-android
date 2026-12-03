package io.github.russianranger.cohclientinteractive;

/**
 * ConsolePort controller layer: SVG path data (the mockup's 24x24 icons, CpIcons) as move, line,
 * cubic and close calls, so CpHudView can fill an android.graphics.Path without resources.
 * Supports M L H V C S Q T A Z in absolute and relative forms; arcs become cubic segments of at
 * most 90 degrees (SVG 1.1 implementation notes F.6.5 and F.6.6). No Android classes.
 */
public final class CpSvgPath {
    public interface Builder {
        void moveTo(float x,float y);
        void lineTo(float x,float y);
        void cubicTo(float x1,float y1,float x2,float y2,float x,float y);
        void close();
    }
    private final String d;private int i;
    private CpSvgPath(String d){this.d=d;}

    public static void parse(String d,Builder out){new CpSvgPath(d).run(out);}

    private void run(Builder out){
        float x=0,y=0,startX=0,startY=0,lastCx=0,lastCy=0,lastQx=0,lastQy=0;
        char command=0,previous=0;
        while(true){
            skip();
            if(i>=d.length())return;
            char c=d.charAt(i);
            if(Character.isLetter(c)){command=c;i++;}
            else if(command==0)throw new IllegalArgumentException("Path data must start with a command");
            else if(command=='z'||command=='Z')throw new IllegalArgumentException("Number after close");
            boolean rel=Character.isLowerCase(command);
            float ox=rel?x:0,oy=rel?y:0;
            switch(Character.toUpperCase(command)){
                case 'M':{x=ox+num();y=oy+num();startX=x;startY=y;out.moveTo(x,y);command=rel?'l':'L';break;}
                case 'L':{x=ox+num();y=oy+num();out.lineTo(x,y);break;}
                case 'H':{x=ox+num();out.lineTo(x,y);break;}
                case 'V':{y=oy+num();out.lineTo(x,y);break;}
                case 'C':{float x1=ox+num(),y1=oy+num(),x2=ox+num(),y2=oy+num();x=ox+num();y=oy+num();out.cubicTo(x1,y1,x2,y2,x,y);lastCx=x2;lastCy=y2;break;}
                case 'S':{
                    boolean smooth="CcSs".indexOf(previous)>=0;
                    float x1=smooth?2*x-lastCx:x,y1=smooth?2*y-lastCy:y,x2=ox+num(),y2=oy+num();
                    x=ox+num();y=oy+num();out.cubicTo(x1,y1,x2,y2,x,y);lastCx=x2;lastCy=y2;break;
                }
                case 'Q':{float qx=ox+num(),qy=oy+num(),ex=ox+num(),ey=oy+num();quad(out,x,y,qx,qy,ex,ey);lastQx=qx;lastQy=qy;x=ex;y=ey;break;}
                case 'T':{
                    boolean smooth="QqTt".indexOf(previous)>=0;
                    float qx=smooth?2*x-lastQx:x,qy=smooth?2*y-lastQy:y,ex=ox+num(),ey=oy+num();
                    quad(out,x,y,qx,qy,ex,ey);lastQx=qx;lastQy=qy;x=ex;y=ey;break;
                }
                case 'A':{
                    float rx=num(),ry=num(),angle=num();boolean large=flag(),sweep=flag();
                    float ex=ox+num(),ey=oy+num();arc(out,x,y,rx,ry,angle,large,sweep,ex,ey);x=ex;y=ey;break;
                }
                case 'Z':{out.close();x=startX;y=startY;break;}
                default:throw new IllegalArgumentException("Unsupported path command "+command);
            }
            previous=command;
        }
    }
    private static void quad(Builder out,float x0,float y0,float qx,float qy,float x,float y){
        out.cubicTo(x0+2f/3f*(qx-x0),y0+2f/3f*(qy-y0),x+2f/3f*(qx-x),y+2f/3f*(qy-y),x,y);
    }
    private void skip(){while(i<d.length()&&(Character.isWhitespace(d.charAt(i))||d.charAt(i)==','))i++;}
    private boolean flag(){
        skip();
        if(i>=d.length())throw new IllegalArgumentException("Missing arc flag");
        char c=d.charAt(i++);
        if(c!='0'&&c!='1')throw new IllegalArgumentException("Arc flags are 0 or 1");
        return c=='1';
    }
    private float num(){
        skip();
        int start=i;
        if(i<d.length()&&(d.charAt(i)=='+'||d.charAt(i)=='-'))i++;
        boolean digits=false,dot=false;
        while(i<d.length()){
            char c=d.charAt(i);
            if(c>='0'&&c<='9'){digits=true;i++;}
            else if(c=='.'&&!dot){dot=true;i++;}
            else break;
        }
        if(digits&&i<d.length()&&(d.charAt(i)=='e'||d.charAt(i)=='E')){
            int mark=i++;
            if(i<d.length()&&(d.charAt(i)=='+'||d.charAt(i)=='-'))i++;
            int exp=i;while(i<d.length()&&Character.isDigit(d.charAt(i)))i++;
            if(exp==i)i=mark;
        }
        if(!digits)throw new IllegalArgumentException("Expected a number at "+start+" in "+d);
        return Float.parseFloat(d.substring(start,i));
    }
    static void arc(Builder out,float x0,float y0,float rx,float ry,float angleDegrees,boolean large,boolean sweep,float x,float y){
        if(x0==x&&y0==y)return;
        if(rx==0||ry==0){out.lineTo(x,y);return;}
        double phi=Math.toRadians(angleDegrees),cos=Math.cos(phi),sin=Math.sin(phi);
        double rX=Math.abs(rx),rY=Math.abs(ry);
        double dx2=(x0-x)/2.0,dy2=(y0-y)/2.0;
        double x1p=cos*dx2+sin*dy2,y1p=-sin*dx2+cos*dy2;
        double lambda=x1p*x1p/(rX*rX)+y1p*y1p/(rY*rY);
        if(lambda>1){double s=Math.sqrt(lambda);rX*=s;rY*=s;}
        double num=rX*rX*rY*rY-rX*rX*y1p*y1p-rY*rY*x1p*x1p,den=rX*rX*y1p*y1p+rY*rY*x1p*x1p;
        double coef=(large==sweep?-1:1)*Math.sqrt(Math.max(0,num/den));
        double cxp=coef*(rX*y1p/rY),cyp=coef*(-rY*x1p/rX);
        double cx=cos*cxp-sin*cyp+(x0+x)/2.0,cy=sin*cxp+cos*cyp+(y0+y)/2.0;
        double ux=(x1p-cxp)/rX,uy=(y1p-cyp)/rY,vx=(-x1p-cxp)/rX,vy=(-y1p-cyp)/rY;
        double theta=Math.atan2(uy,ux),delta=Math.atan2(ux*vy-uy*vx,ux*vx+uy*vy);
        if(!sweep&&delta>0)delta-=2*Math.PI;else if(sweep&&delta<0)delta+=2*Math.PI;
        int segments=(int)Math.ceil(Math.abs(delta)/(Math.PI/2)-1e-9);
        if(segments<1)segments=1;
        double step=delta/segments,t=4.0/3.0*Math.tan(step/4);
        for(int s=0;s<segments;s++){
            double a1=theta+s*step,a2=a1+step,c1=Math.cos(a1),s1=Math.sin(a1),c2=Math.cos(a2),s2=Math.sin(a2);
            double[] p1=map(c1-t*s1,s1+t*c1,cx,cy,rX,rY,cos,sin),p2=map(c2+t*s2,s2-t*c2,cx,cy,rX,rY,cos,sin);
            double[] e=s==segments-1?new double[]{x,y}:map(c2,s2,cx,cy,rX,rY,cos,sin);
            out.cubicTo((float)p1[0],(float)p1[1],(float)p2[0],(float)p2[1],(float)e[0],(float)e[1]);
        }
    }
    private static double[] map(double ux,double uy,double cx,double cy,double rx,double ry,double cos,double sin){
        return new double[]{cx+rx*cos*ux-ry*sin*uy,cy+rx*sin*ux+ry*cos*uy};
    }
}
