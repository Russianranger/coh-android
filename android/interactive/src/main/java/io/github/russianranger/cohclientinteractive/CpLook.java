package io.github.russianranger.cohclientinteractive;

/**
 * ConsolePort controller layer, mouse look (0.13.100): where the parked pointer goes for a
 * stick deflection. The game (client patch 0143, win/input.c) reads the same numbers back:
 *
 *   reach = two fifths of the game's height (240 at 800x600, at least 40), rest = reach / 10;
 *   offset from the middle = 0 for no deflection, else rest + |deflection| x (reach - rest);
 *   the game's deflection = (|offset| - rest) / (reach - rest), nothing inside rest.
 *
 * The rest zone lets the two sides disagree about the middle by a few pixels without the
 * camera drifting. Both offsets are even, and their lowest bits carry the beat, a counter from
 * 0 to 3: the game does not read those bits, it only sees that the pointer still changes
 * (two bits, so that a slow game that looks at the pointer every other beat still sees a
 * change). No Android classes.
 */
final class CpLook {
    static final int BEATS=4;
    private CpLook(){}
    static int reach(int height){return Math.max(40,height*2/5);}
    static int rest(int height){return reach(height)/10;}
    /** Pixels from the middle for a deflection of -1 to 1. */
    static int offset(float deflection,int height){
        if(!Float.isFinite(deflection)||deflection==0)return 0;
        int reach=reach(height),rest=rest(height);
        int size=Math.round(rest+Math.min(1f,Math.abs(deflection))*(reach-rest));
        return deflection<0?-size:size;
    }
    /** Even, away from the middle, so full deflection stays full. */
    private static int even(int offset){return offset<0?-((1-offset)/2*2):(offset+1)/2*2;}
    /** {x, y} in the game's pixels, inside the game; beat is 0 to 3. */
    static int[] pointer(float x,float y,int beat,int width,int height){
        int px=width/2+even(offset(x,height))+(beat&1),py=height/2+even(offset(y,height))+(beat>>1&1);
        return new int[]{Math.max(0,Math.min(width-1,px)),Math.max(0,Math.min(height-1,py))};
    }
}
