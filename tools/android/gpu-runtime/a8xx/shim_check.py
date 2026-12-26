#!/usr/bin/env python3
"""Checks that need no GPU: the guest's own OpenGL layer on the newly built Turnip.

On the device the game's OpenGL goes through Zink 22.3.6, from the guest's Debian base, to
the app's private Turnip. Whether that old Zink accepts a much newer Turnip showing an Adreno
830 is one of the things nobody can try without the device. Mesa's DRM shim lets Turnip start
as if a chosen Adreno were present; nothing is drawn (the shim executes no command stream).
This script runs inside a container made from the guest's exact base system and asks, for
each chip: does a Vulkan device come up and what does it call itself; does an OpenGL context
come up on it; which version and which of the extensions the game's own probe requires does
it offer. It proves nothing about pictures, speed or the KGSL back end.
"""
import argparse
import ctypes
import json
import os
from pathlib import Path
import subprocess
import sys
import time

CHIPS = ('740', '830')
REQUIRED_EXTENSIONS = ('GL_ARB_multitexture', 'GL_ARB_texture_compression', 'GL_ARB_vertex_program',
                       'GL_ARB_fragment_program', 'GL_EXT_framebuffer_object', 'GL_ARB_vertex_buffer_object',
                       'GL_EXT_texture_compression_s3tc', 'GL_ARB_texture_non_power_of_two', 'GL_EXT_bgra')
DISPLAY = ':77'


class XVisualInfo(ctypes.Structure):
    _fields_ = [('visual', ctypes.c_void_p), ('visualid', ctypes.c_ulong), ('screen', ctypes.c_int),
                ('depth', ctypes.c_int), ('klass', ctypes.c_int), ('red_mask', ctypes.c_ulong),
                ('green_mask', ctypes.c_ulong), ('blue_mask', ctypes.c_ulong), ('colormap_size', ctypes.c_int),
                ('bits_per_rgb', ctypes.c_int)]


class XSetWindowAttributes(ctypes.Structure):
    _fields_ = [('background_pixmap', ctypes.c_ulong), ('background_pixel', ctypes.c_ulong),
                ('border_pixmap', ctypes.c_ulong), ('border_pixel', ctypes.c_ulong), ('bit_gravity', ctypes.c_int),
                ('win_gravity', ctypes.c_int), ('backing_store', ctypes.c_int), ('backing_planes', ctypes.c_ulong),
                ('backing_pixel', ctypes.c_ulong), ('save_under', ctypes.c_int), ('event_mask', ctypes.c_long),
                ('do_not_propagate_mask', ctypes.c_long), ('override_redirect', ctypes.c_int),
                ('colormap', ctypes.c_ulong), ('cursor', ctypes.c_ulong)]


def gl_child():
    """One OpenGL context through GLX, as Wine makes one; print what it says about itself."""
    out = {'stage': 'libraries'}
    try:
        x11, gl = ctypes.CDLL('libX11.so.6'), ctypes.CDLL('libGL.so.1')
        x11.XOpenDisplay.restype = ctypes.c_void_p
        x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
        out['stage'] = 'display'
        display = x11.XOpenDisplay(None)
        if not display:
            raise RuntimeError('no X display')
        x11.XDefaultScreen.argtypes = [ctypes.c_void_p]
        screen = x11.XDefaultScreen(display)
        x11.XRootWindow.restype = ctypes.c_ulong
        x11.XRootWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
        root = x11.XRootWindow(display, screen)
        out['stage'] = 'visual'
        attributes = (ctypes.c_int * 11)(4, 5, 8, 8, 9, 8, 10, 8, 12, 24, 0)   # RGBA, double buffer, 8/8/8, depth 24
        gl.glXChooseVisual.restype = ctypes.POINTER(XVisualInfo)
        gl.glXChooseVisual.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.POINTER(ctypes.c_int)]
        visual = gl.glXChooseVisual(display, screen, attributes)
        if not visual:
            raise RuntimeError('no GLX visual')
        out['stage'] = 'window'
        x11.XCreateColormap.restype = ctypes.c_ulong
        x11.XCreateColormap.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_int]
        window_attributes = XSetWindowAttributes()
        window_attributes.colormap = x11.XCreateColormap(display, root, visual.contents.visual, 0)
        x11.XCreateWindow.restype = ctypes.c_ulong
        x11.XCreateWindow.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_int, ctypes.c_uint,
                                      ctypes.c_uint, ctypes.c_uint, ctypes.c_int, ctypes.c_uint, ctypes.c_void_p,
                                      ctypes.c_ulong, ctypes.POINTER(XSetWindowAttributes)]
        window = x11.XCreateWindow(display, root, 0, 0, 64, 64, 0, visual.contents.depth, 1, visual.contents.visual,
                                   (1 << 13) | (1 << 3), ctypes.byref(window_attributes))   # colormap, border pixel
        x11.XMapWindow.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        x11.XMapWindow(display, window)
        x11.XSync.argtypes = [ctypes.c_void_p, ctypes.c_int]
        x11.XSync(display, 0)
        out['stage'] = 'context'
        gl.glXCreateContext.restype = ctypes.c_void_p
        gl.glXCreateContext.argtypes = [ctypes.c_void_p, ctypes.POINTER(XVisualInfo), ctypes.c_void_p, ctypes.c_int]
        context = gl.glXCreateContext(display, visual, None, 1)
        if not context:
            raise RuntimeError('no GLX context')
        out['stage'] = 'current'
        gl.glXMakeCurrent.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p]
        if not gl.glXMakeCurrent(display, window, context):
            raise RuntimeError('the context could not be made current')
        out['stage'] = 'strings'
        gl.glGetString.restype = ctypes.c_char_p
        gl.glGetString.argtypes = [ctypes.c_uint]
        text = lambda name: (gl.glGetString(name) or b'').decode('latin-1')
        out.update(gl_vendor=text(0x1F00)[:200], gl_renderer=text(0x1F01)[:200], gl_version=text(0x1F02)[:200],
                   glsl_version=text(0x8B8C)[:200])
        extensions = text(0x1F03).split()
        out.update(extension_count=len(extensions),
                   required_extensions={name: name in extensions for name in REQUIRED_EXTENSIONS})
        out['stage'] = 'limits'
        value = ctypes.c_int(0)
        gl.glGetIntegerv.argtypes = [ctypes.c_uint, ctypes.POINTER(ctypes.c_int)]
        limits = {}
        for name, code in (('max_texture_size', 0x0D33), ('max_texture_units', 0x84E2)):
            value.value = -1
            gl.glGetIntegerv(code, ctypes.byref(value))
            limits[name] = value.value
        if 'GL_ARB_fragment_program' in extensions:
            gl.glGetProgramivARB.argtypes = [ctypes.c_uint, ctypes.c_uint, ctypes.POINTER(ctypes.c_int)]
            for name, code in (('fp_max_local_parameters', 0x88B4), ('fp_max_temporaries', 0x88A5),
                               ('fp_max_native_temporaries', 0x88A7)):
                value.value = -1
                gl.glGetProgramivARB(0x8804, code, ctypes.byref(value))
                limits[name] = value.value
        gl.glGetError.restype = ctypes.c_uint
        out.update(limits=limits, gl_error=gl.glGetError(), stage='done')
    except Exception as failure:   # a refused step is a result here, not a crash
        out['error'] = (type(failure).__name__ + ': ' + str(failure))[:300]
    print('COH_SHIM_GL ' + json.dumps(out, sort_keys=True), flush=True)


def marked_line(text, prefix):
    for line in text.splitlines():
        if line.startswith(prefix):
            try:
                return json.loads(line[len(prefix):])
            except ValueError:
                return {'unreadable': line[:300]}
    return None


def run(command, environment, timeout):
    started = time.monotonic()
    try:
        done = subprocess.run(command, env=environment, capture_output=True, text=True, timeout=timeout, errors='replace')
        return {'exit_code': done.returncode, 'seconds': round(time.monotonic() - started, 2),
                'stdout': done.stdout[-6000:], 'stderr': done.stderr[-3000:]}
    except subprocess.TimeoutExpired as late:
        text = lambda data: (data.decode('utf-8', 'replace') if isinstance(data, bytes) else data or '')
        return {'exit_code': None, 'timed_out': True, 'seconds': round(time.monotonic() - started, 2),
                'stdout': text(late.stdout)[-6000:], 'stderr': text(late.stderr)[-3000:]}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--child', choices=('gl',))
    parser.add_argument('--shim', type=Path)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if args.child == 'gl':
        return gl_child()
    work = Path('/tmp/coh-shim-check')
    work.mkdir(mode=0o700, exist_ok=True)
    icd = work / 'turnip-shim-icd.json'
    icd.write_text(json.dumps({'file_format_version': '1.0.0',
                               'ICD': {'library_path': str(args.shim / 'libvulkan_freedreno.so'), 'api_version': '1.3.0'}}))
    xserver = subprocess.Popen(['/usr/bin/Xtigervnc', DISPLAY, '-geometry', '800x600', '-depth', '24', '-ac',
                                '-nolisten', 'tcp', '-rfbport', '-1', '-rfbunixpath', str(work / 'vnc.sock'),
                                '-SecurityTypes', 'None', '-localhost'],
                               stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    socket_path = Path('/tmp/.X11-unix/X' + DISPLAY[1:])
    deadline = time.monotonic() + 20
    while not socket_path.exists() and xserver.poll() is None and time.monotonic() < deadline:
        time.sleep(.1)
    results = {'format': 1, 'x_server_started': socket_path.exists(), 'chips': {},
               'draws_nothing': True, 'kgsl_back_end_exercised': False}
    base = {'PATH': '/usr/sbin:/usr/bin:/sbin:/bin', 'HOME': str(work), 'DISPLAY': DISPLAY, 'LANG': 'C',
            'VK_DRIVER_FILES': str(icd), 'VK_ICD_FILENAMES': str(icd),
            'LD_PRELOAD': str(args.shim / 'libfreedreno_noop_drm_shim.so')}
    try:
        for chip in CHIPS:
            environment = dict(base, FD_GPU_ID=chip)
            vulkan = run([str(args.shim / 'coh-vulkan-gpu-probe-fixture')], environment, 60)
            vulkan['result'] = marked_line(vulkan.pop('stdout'), 'COH_VULKAN_GPU_PROBE_V2 ')
            opengl = run([sys.executable, str(Path(__file__).resolve()), '--child', 'gl'],
                         dict(environment, MESA_LOADER_DRIVER_OVERRIDE='zink', MESA_VK_WSI_DEBUG='sw'), 120)
            opengl['result'] = marked_line(opengl.pop('stdout'), 'COH_SHIM_GL ')
            results['chips'][chip] = {'vulkan': vulkan, 'opengl': opengl}
    finally:
        xserver.terminate()
        try:
            xserver.wait(timeout=10)
        except subprocess.TimeoutExpired:
            xserver.kill()
    first, second = (results['chips'][chip]['opengl'].get('result') or {} for chip in CHIPS)
    results['comparison'] = {
        'both_contexts_came_up': first.get('stage') == 'done' and second.get('stage') == 'done',
        'same_gl_version': first.get('gl_version') is not None and first.get('gl_version') == second.get('gl_version'),
        'required_extensions_missing': {chip: sorted(name for name, present in
            ((results['chips'][chip]['opengl'].get('result') or {}).get('required_extensions') or {}).items() if not present)
            for chip in CHIPS}}
    text = json.dumps(results, indent=1, sort_keys=True)
    if args.output:
        args.output.write_text(text + '\n')
    print('COH_SHIM_CHECK ' + json.dumps(results, sort_keys=True))


if __name__ == '__main__':
    main()
