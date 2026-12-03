package io.github.russianranger.cohclientinteractive;

import java.util.*;

/**
 * ConsolePort controller layer: the approved mockup's icons (24x24 SVG path data, drawn as
 * round-capped strokes), copied from integrations/consoleport/reference/consoleport_hud_mockup.dc.html;
 * test_consoleport_java.py checks they still match it. CpSvgPath reads them.
 */
final class CpIcons {
    static final Map<String,String> ICONS;
    /** D-pad glyph chevrons, keyed by ControllerInput source. */
    static final Map<String,String> CHEVRONS;
    static final String LOCK="M7 11V8a5 5 0 0 1 10 0v3M5 11h14v10H5z";
    /** Not in the mockup (0.13.99, the keyboard actions): a keyboard in the icons' style. */
    static final String KEYBOARD="M3.5 6.5h17v11h-17zM7 10h1M10.5 10h1M14 10h1M17 10h.5M7 13.5h1M16.5 13.5h1M10 13.5h4.5";
    /** Not in the mockup (0.13.100, the right stick's two modes): an eye for mouse look, an arrow for the free cursor. */
    static final String LOOK="M2.5 12c2.4-4.2 5.6-6.3 9.5-6.3s7.1 2.1 9.5 6.3c-2.4 4.2-5.6 6.3-9.5 6.3s-7.1-2.1-9.5-6.3zM12 9a3 3 0 1 0 0 6a3 3 0 1 0 0-6";
    static final String CURSOR="M6 3.5v15l4-3.6 2.6 5.6 2.3-1.1-2.6-5.5h5.2z";
    static {
        Map<String,String> m=new LinkedHashMap<>();
        m.put("flare","M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5L18 18M6 18l2.5-2.5M15.5 8.5L18 6M12 9.5a2.5 2.5 0 1 0 0 5a2.5 2.5 0 1 0 0-5");
        m.put("bolt","M13 2L5 13.5h6L10 22l9-12.5h-6z");
        m.put("flame","M12 2.5c1.2 3.2 5 5.2 5 10a5 5 0 0 1-10 0c0-2.2 1-3.6 2.2-4.8.2 1.8 1 2.8 2.3 3.1C11 8 11.3 5 12 2.5z");
        m.put("snipe","M12 2v5M12 17v5M2 12h5M17 12h5M12 7.5a4.5 4.5 0 1 0 0 9a4.5 4.5 0 1 0 0-9M12 11v2");
        m.put("aim","M12 4a8 8 0 1 0 0 16a8 8 0 1 0 0-16M12 8a4 4 0 1 0 0 8a4 4 0 1 0 0-8M12 11.2v1.6");
        m.put("rain","M8 3l-2 5M13 3l-2 5M18 3l-2 5M7 12l-2 5M12 12l-2 5M17 12l-2 5M6 20.5h12");
        m.put("orb","M12 6.5a5.5 5.5 0 1 0 0 11a5.5 5.5 0 1 0 0-11M12 1.5v2.5M12 20v2.5M1.5 12H4M20 12h2.5M4.6 4.6l1.8 1.8M17.6 17.6l1.8 1.8M4.6 19.4l1.8-1.8M17.6 6.4l1.8-1.8");
        m.put("cone","M3 12h3M6 12l14-7.5M6 12l14 7.5M14 8.5v7M18 6.5v11");
        m.put("ring","M12 3.5a8.5 8.5 0 1 0 0 17a8.5 8.5 0 1 0 0-17M12 8.5a3.5 3.5 0 1 0 0 7a3.5 3.5 0 1 0 0-7");
        m.put("sword","M14.5 4.5L20 4l-.5 5.5L9.5 19.5l-4.5.5.5-4.5zM6 14.5l3.5 3.5M3.5 20.5l2-2");
        m.put("burst","M12 2.5v6M12 15.5v6M2.5 12h6M15.5 12h6M5.3 5.3l4.2 4.2M14.5 14.5l4.2 4.2M5.3 18.7l4.2-4.2M14.5 9.5l4.2-4.2");
        m.put("buildup","M12 21V6M6.5 11.5L12 6l5.5 5.5M5 3h14");
        m.put("burn","M7 20c-2-2-2.5-5 0-8 .5 1.5 1.5 2.5 2.5 2.5C9 10 11 7 13 5c0 3 4 5 4 9 0 3-2 5.5-5 6M5 21.5h14");
        m.put("feet","M8 3.5c1.6 0 2.3 2.2 2.3 4.3S9.4 12 8 12s-2.3-2-2.3-4.2.7-4.3 2.3-4.3zM16 9.5c1.6 0 2.3 2.2 2.3 4.3S17.4 18 16 18s-2.3-2-2.3-4.2.7-4.3 2.3-4.3zM6.5 15h3M14.5 21h3");
        m.put("swirl","M20 12a8 8 0 1 1-2.6-5.9M17.5 2.5v4h4M12 8.5a3.5 3.5 0 1 0 3.5 3.5");
        m.put("consume","M5 7h12v10H5zM17 10h2.5v4H17M8 10v4M11 10v4M14 10v4");
        m.put("inferno","M12 2c2 3.5 6 5.5 6 11a6 6 0 0 1-12 0c0-3 1.5-5 3-6.5 0 2 1 3 2.5 3.5C11 7 11 4.5 12 2zM12 14a2 2 0 1 0 0 4a2 2 0 1 0 0-4");
        m.put("hasten","M12 4.5a7.5 7.5 0 1 0 0 15a7.5 7.5 0 1 0 0-15M12 8v4l3 2M3 5l2.5-2M21 5l-2.5-2");
        m.put("aid","M12 20.5s-7.5-4.6-7.5-10.2A4.2 4.2 0 0 1 12 7.6a4.2 4.2 0 0 1 7.5 2.7c0 5.6-7.5 10.2-7.5 10.2zM12 10v5.5M9.2 12.8h5.6");
        m.put("rest","M4 9h5.5L4 15h5.5M13 4.5h4.5l-4.5 5h4.5M5 20h14");
        m.put("shield","M12 2.5l7.5 3v6.2c0 4.6-3.2 7.9-7.5 9.8-4.3-1.9-7.5-5.2-7.5-9.8V5.5z");
        m.put("weave","M4 5c5 0 4 14 9 14M10 5c5 0 4 14 9 14");
        m.put("cj","M12 3.5v9.5M8 7.5l4-4 4 4M5 20.5c2-3.2 4.3-4.5 7-4.5s5 1.3 7 4.5");
        m.put("fist","M7.5 11V7.2a1.6 1.6 0 0 1 3.2 0V10M10.7 10V6.2a1.6 1.6 0 0 1 3.2 0V10M13.9 10V7.2a1.6 1.6 0 0 1 3.2 0v5.3c0 4.5-2.6 8-6.6 8-3 0-5.3-2.2-5.3-5.6 0-2.4 1.1-3.9 2.3-4.9");
        m.put("jump","M12 3v10M8 7l4-4 4 4M4 20.5h16M7 16.5h10");
        m.put("clear","M12 3.5a8.5 8.5 0 1 0 0 17a8.5 8.5 0 1 0 0-17M8.8 8.8l6.4 6.4M15.2 8.8l-6.4 6.4");
        m.put("hand","M8.5 12.5V5.8a1.5 1.5 0 0 1 3 0v5M11.5 10.5V4.5a1.5 1.5 0 0 1 3 0v6M14.5 10.5V6.3a1.5 1.5 0 0 1 3 0v7.5c0 4.2-2.6 7.2-6.3 7.2-2.6 0-4.1-1.4-5.6-3.9L3.9 14a1.5 1.5 0 0 1 2.6-1.5l2 2.7");
        m.put("follow","M4 12h12.5M12 6.5l5.5 5.5-5.5 5.5M20.5 5v14");
        m.put("next","M9 5l7 7-7 7");
        m.put("prev","M15 5l-7 7 7 7");
        m.put("near","M12 2.5v4M12 17.5v4M2.5 12h4M17.5 12h4M12 9a3 3 0 1 0 0 6a3 3 0 1 0 0-6");
        m.put("assist","M5 12h7M9 8.5L12.5 12 9 15.5M16.5 5.5a6.5 6.5 0 1 1 0 13");
        m.put("autorun","M5 6l6 6-6 6M12 6l6 6-6 6");
        m.put("map","M3 6.5l6-2.5 6 2.5 6-2.5v13.5l-6 2.5-6-2.5-6 2.5zM9 4v13.5M15 6.5V20");
        m.put("wheel","M12 3.5a8.5 8.5 0 1 0 0 17a8.5 8.5 0 1 0 0-17M12 3.5v5M12 15.5v5M3.5 12h5M15.5 12h5");
        m.put("sprint","M13 3.5a1.8 1.8 0 1 0 0 3.6a1.8 1.8 0 1 0 0-3.6M9 21l2.5-5.5L9 12l3.5-4 3 3.5H19M11.5 15.5L15 18v3M5 9.5l3-2");
        m.put("speed","M3 8h9M1.5 12h10.5M3 16h9M14.5 6l5.5 6-5.5 6");
        m.put("fly","M2.5 14c4.5 0 7-3 9.5-8.5 2.5 5.5 5 8.5 9.5 8.5M7 14.5l5 5 5-5");
        m.put("sjump","M6 20c1-6 3-11 6-15 3 4 5 9 6 15M9.5 13h5");
        m.put("tele","M12 2.5v4M12 17.5v4M4.5 7l3 2M16.5 15l3 2M4.5 17l3-2M16.5 9l3-2M12 9.2a2.8 2.8 0 1 0 0 5.6a2.8 2.8 0 1 0 0-5.6");
        m.put("portal","M12 4a8 8 0 1 1-7.4 5M3.5 4v5h5");
        m.put("door","M6 21V3.5h12V21M3 21h18M14 12.5h1");
        m.put("base","M3 11l9-7 9 7M5 10v10.5h14V10M10 20.5v-6h4v6");
        m.put("insp","M12 3c3 4 6.5 7 6.5 11A6.5 6.5 0 0 1 5.5 14C5.5 10 9 7 12 3z");
        m.put("pin","M12 21s-6.5-6.2-6.5-11.2a6.5 6.5 0 0 1 13 0C18.5 14.8 12 21 12 21zM12 7.3a2.4 2.4 0 1 0 0 4.8a2.4 2.4 0 1 0 0-4.8");
        m.put("stop","M8 3.5h8l4.5 4.5v8L16 20.5H8L3.5 16V8zM8 12h8");
        m.put("passive","M12 3.5a8.5 8.5 0 1 0 0 17a8.5 8.5 0 1 0 0-17M6 6l12 12");
        m.put("dismiss","M6 6l12 12M18 6L6 18");
        m.put("star","M12 2.8l2.7 5.6 6.1.8-4.5 4.2 1.2 6.1L12 16.6l-5.5 2.9 1.2-6.1-4.5-4.2 6.1-.8z");
        m.put("hex","M12 2.5l8.2 4.75v9.5L12 21.5l-8.2-4.75v-9.5zM12 8.5a3.5 3.5 0 1 0 0 7a3.5 3.5 0 1 0 0-7");
        m.put("box","M3.5 7.5L12 3.5l8.5 4v9L12 20.5l-8.5-4zM3.5 7.5L12 11.5l8.5-4M12 11.5v9");
        m.put("scroll","M7 3.5h10.5A2 2 0 0 1 19.5 5.5v15H9a2 2 0 0 1-2-2zM7 3.5a2 2 0 0 0-2 2v2h2M10 9h6.5M10 13h6.5");
        m.put("person","M12 3.5a4 4 0 1 0 0 8a4 4 0 1 0 0-8M4 21c1-4.2 4.1-6.5 8-6.5s7 2.3 8 6.5");
        m.put("badge","M12 2.5l2.1 3.9 4.4.6-3.2 3 .8 4.3L12 12.2l-4.1 2.1.8-4.3-3.2-3 4.4-.6zM8.5 14.5L7 21.5l5-2.6 5 2.6-1.5-7");
        m.put("gear","M12 8.8a3.2 3.2 0 1 0 0 6.4a3.2 3.2 0 1 0 0-6.4M12 2.5v3M12 18.5v3M2.5 12h3M18.5 12h3M5.3 5.3l2.1 2.1M16.6 16.6l2.1 2.1M5.3 18.7l2.1-2.1M16.6 7.4l2.1-2.1");
        ICONS=Collections.unmodifiableMap(m);
        Map<String,String> c=new LinkedHashMap<>();
        c.put("DpadUp","M6.5 14.5l5.5-5.5 5.5 5.5");
        c.put("DpadDown","M6.5 9.5l5.5 5.5 5.5-5.5");
        c.put("DpadLeft","M14.5 6.5L9 12l5.5 5.5");
        c.put("DpadRight","M9.5 6.5L15 12l-5.5 5.5");
        CHEVRONS=Collections.unmodifiableMap(c);
    }
    private CpIcons(){}
    /** The icon for a key, or the star when the key is unknown. */
    static String get(String key){
        if("keyboard".equals(key))return KEYBOARD;
        if("look".equals(key))return LOOK;
        if("cursor".equals(key))return CURSOR;
        String d=ICONS.get(key);return d!=null?d:ICONS.get("star");
    }
}
