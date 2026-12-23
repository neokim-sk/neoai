"""까꿍 동물 쇼츠 (1080x1920, 28.8초). 음악: '작은 별' 멜로디(퍼블릭 도메인)를 직접 합성.
사용: python make_short.py Jua-Regular.ttf out.mp4 [--still 초 out.png]
필요: numpy, skia-python, ffmpeg / 폰트: Google Fonts Jua (OFL)"""
import sys, math, wave, subprocess, tempfile, os
import numpy as np, skia

W, H, FPS, SR = 1080, 1920, 30, 44100
BEAT = 0.6                 # 100 BPM
SCENE = 8 * BEAT           # 장면당 8박
DUR = 6 * SCENE
FONT = skia.Typeface.MakeFromFile(sys.argv[1])

# 이름, 울음소리, 몸색, 안쪽색, 배경색
ANIMALS = [
    ("토끼", "깡충깡충", "#FFFFFF", "#FFB7C9", "#BFE6FF"),
    ("곰",   "쿵쿵쿵",   "#B9825A", "#F0D2B0", "#FFE7A8"),
    ("병아리", "삐약삐약", "#FFD83D", "#FF9A3C", "#CDEFC4"),
    ("고양이", "야옹야옹", "#FFB45E", "#FFE3C2", "#DDD2FF"),
    ("돼지", "꿀꿀꿀",   "#FFAFC0", "#F57F9B", "#FFE0CC"),
]
BGS = [a[4] for a in ANIMALS] + ["#C9ECFF"]
DARK = "#4A3B3B"

def rgb(h): return tuple(int(h[i:i+2], 16) for i in (1, 3, 5))
def P(h, stroke=0, a=255):
    p = skia.Paint(AntiAlias=True, Color=skia.Color(*rgb(h), a))
    if stroke:
        p.setStyle(skia.Paint.kStroke_Style); p.setStrokeWidth(stroke)
        p.setStrokeCap(skia.Paint.kRound_Cap)
    return p
def oval(c, x, y, rx, ry, p): c.drawOval(skia.Rect.MakeLTRB(x-rx, y-ry, x+rx, y+ry), p)
def poly(c, pts, p):
    path = skia.Path(); path.moveTo(*pts[0])
    for q in pts[1:]: path.lineTo(*q)
    path.close(); c.drawPath(path, p)
def smooth(x): x = min(1, max(0, x)); return x*x*(3-2*x)
def pop(x):  # 부드럽게 살짝 넘쳤다 돌아오는 등장
    x = min(1, max(0, x)); return 1 + 2.2*(x-1)**3 + 1.2*(x-1)**2
def text(c, s, y, size, color, scale=1.0):
    f = skia.Font(FONT, size); w = f.measureText(s)
    c.save(); c.translate(W/2, y); c.scale(scale, scale)
    o = P("#FFFFFF", size*.2); o.setStrokeJoin(skia.Paint.kRound_Join)
    c.drawString(s, -w/2, size*.35, f, o); c.drawString(s, -w/2, size*.35, f, P(color)); c.restore()

def animal(c, i, x, y, s, t, wave_arm):
    """(x, y)=머리 중심"""
    name, _, col, inner, _ = ANIMALS[i]
    c.save(); c.translate(x, y); c.scale(s, s)
    c.rotate(5*math.sin(math.pi*t/BEAT)*wave_arm)
    body, inn = P(col), P(inner)
    for sx in (-1, 1):   # 팔
        c.save(); c.translate(sx*150, 260)
        c.rotate(-sx*(35 + 85*wave_arm + 15*wave_arm*math.sin(2*math.pi*t/BEAT)))
        oval(c, 0, 85, 48, 110, body); c.restore()
    oval(c, 0, 370, 200, 230, body); oval(c, 0, 400, 130, 160, P("#FFFFFF" if i != 0 else inner, a=150))
    for sx in (-1, 1):   # 귀
        if i == 0:
            c.save(); c.translate(sx*95, -170); c.rotate(sx*(10+4*math.sin(math.pi*t/BEAT)))
            oval(c, 0, -120, 58, 175, body); oval(c, 0, -115, 30, 130, inn); c.restore()
        elif i == 1:
            oval(c, sx*165, -160, 78, 78, body); oval(c, sx*165, -160, 44, 44, inn)
        elif i in (3, 4):
            poly(c, [(sx*215, -60), (sx*205, -275), (sx*50, -190)], body)
            poly(c, [(sx*182, -110), (sx*180, -225), (sx*90, -180)], inn)
    if i == 2:
        for a in (-28, 0, 28):
            c.save(); c.translate(0, -195); c.rotate(a); oval(c, 0, -38, 17, 52, inn); c.restore()
    oval(c, 0, 0, 240, 215, body)
    blink = .1 if (t % 3.1) < .13 else 1
    for sx in (-1, 1):
        oval(c, sx*92, -15, 27, 34*blink, P(DARK))
        if blink == 1: oval(c, sx*92+9, -27, 10, 11, P("#FFFFFF"))
        oval(c, sx*158, 55, 36, 25, P("#FF7F9A", a=130))
    if i == 2:
        poly(c, [(-42, 38), (42, 38), (0, 88)], inn)
    elif i == 4:
        oval(c, 0, 48, 68, 48, inn)
        for sx in (-1, 1): oval(c, sx*24, 48, 11, 17, P("#C9566F"))
    else:
        if i == 1: oval(c, 0, 65, 85, 65, inn)
        oval(c, 0, 38, 22, 16, P(DARK if i == 1 else "#F0708C"))
        if i == 3:
            for sx in (-1, 1):
                for d in (-1, 1): c.drawLine(sx*130, 52+d*14, sx*225, 50+d*32, P(DARK, 6))
    if i != 2:   # 웃는 입
        yy = 92 if i == 4 else 55
        c.drawArc(skia.Rect.MakeLTRB(-48, yy-22, 48, yy+44), 25, 130, False, P(DARK, 9))
    c.restore()

def bush(c, dy=0):
    for x, y, r in ((130, 1500, 210), (360, 1420, 230), (600, 1400, 240), (850, 1440, 230), (1010, 1520, 190)):
        oval(c, x, y+dy, r, r, P("#7CCB7A"))
    c.drawRect(skia.Rect.MakeLTRB(0, 1500+dy, W, H+600), P("#7CCB7A"))
    for x, y, col in ((110, 1530, "#FFFFFF"), (250, 1720, "#FFE066"), (980, 1540, "#FFB7C9"), (810, 1740, "#FFFFFF")):
        for k in range(5):
            a = k*2*math.pi/5; oval(c, x+26*math.cos(a), y+dy+26*math.sin(a), 19, 19, P(col))
        oval(c, x, y+dy, 15, 15, P("#FFB03A"))

def frame(c, t):
    k = min(5, int(t/SCENE)); u = t - k*SCENE
    # 배경색은 장면 전환 때 천천히 섞는다 (번쩍임 방지)
    a, b = np.array(rgb(BGS[k-1])), np.array(rgb(BGS[k])); m = smooth(u/.8)
    c.clear(skia.Color(*[int(v) for v in a+(b-a)*m]))
    oval(c, 900, 230, 105, 105, P("#FFE066"))
    for x0, y, s, v in ((100, 330, 1, 1), (700, 560, .75, 1)):
        x = (x0 + v*t*(W+400)/DUR) % (W+400) - 200
        for dx, dy, r in ((-75, 12, 55), (0, -12, 75), (78, 14, 52)): oval(c, x+dx*s, y+dy*s, r*s, r*s, P("#FFFFFF", a=215))
    hop = 28*abs(math.sin(math.pi*u/BEAT))
    out = smooth((u-(SCENE-.4))/.4)
    if k < 5:
        name, snd, *_ = ANIMALS[k]
        reveal = 4*BEAT
        up = pop((u-reveal)/.55) if u >= reveal else 0
        # 숨은 동안 귀와 이마만 살짝 (힌트)
        peek = 1330 + 330*(1-smooth(u/.6)) - 40*math.sin(math.pi*u/(2*BEAT))*(u < reveal)
        y = peek + ((925 if k == 0 else 880)-1330)*up - hop*(up > .9) + 850*out
        animal(c, k, W/2, y, 1.15, t, smooth((u-reveal)/.5))
        bush(c)
        if u < reveal: text(c, "누구일까?", 1420, 150, "#FF8A3D", smooth(u/.4)+.001)
        else:
            text(c, "까꿍!", 250, 200, "#FF5C8A", max(.001, up*(1-out)))
            text(c, name, 1385, 180, "#3D7BFF", max(.001, up*(1-out)))
            text(c, snd, 1535, 92, "#6A5ACD", max(.001, up*(1-out)))
    else:
        spots = [(300, 800, 0), (780, 800, 1), (540, 1020, 2), (220, 1210, 3), (860, 1210, 4)]
        for n, (x, yy, i) in enumerate(spots):
            up = pop((u-n*.18)/.6) if u > n*.18 else 0
            h = 24*abs(math.sin(math.pi*(u/BEAT)+(n % 2)*math.pi/2))
            animal(c, i, x, yy+1100*(1-up)-h+1100*out, .62, t, 1)
        bush(c, 90)
        text(c, "모두 까꿍!", 290, 190, "#FF5C8A", max(.001, pop(u/.6)*(1-out)))
        text(c, "또 만나요", 1480, 150, "#3D7BFF", max(.001, smooth(u/.6)*(1-out)))

def music():
    n = int(DUR*SR); L = np.zeros(n + SR*3)
    def add(t0, sig):
        i = int(t0*SR); L[i:i+len(sig)] += sig
    def tone(m, d, vol, parts, decay, att=.006):
        x = np.arange(int(d*SR))/SR; f = 440*2**((m-69)/12)
        s = sum(a*np.sin(2*np.pi*f*r*x)*np.exp(-x*decay*q) for r, a, q in parts)
        return vol*s*np.minimum(1, x/att)*np.minimum(1, (d-x)/.03)
    BOX = ((1, 1, 1), (2, .35, 1.6), (4, .18, 3), (6.2, .05, 6))
    SOFT = ((1, 1, 1), (2, .2, 1.5))
    A = [60, 60, 67, 67, 69, 69, 67, None]; A2 = [65, 65, 64, 64, 62, 62, 60, None]; B = [67, 67, 65, 65, 64, 64, 62, None]
    CA = "C C F C".split(); CA2 = "F C G C".split(); CB = "C F C G".split()
    CH = {"C": (48, 52, 55), "F": (41, 57, 60), "G": (43, 55, 59)}
    for s, (mel, ch) in enumerate(zip([A, A2, B, B, A, A2], [CA, CA2, CB, CB, CA, CA2])):
        for i, m in enumerate(mel):
            t0 = s*SCENE + i*BEAT
            if m:
                add(t0, tone(m+12, 1.5, .30, BOX, 3)); add(t0, tone(m, 1.0, .10, SOFT, 3))
            r = CH[ch[i//2]]
            if i % 2 == 0: add(t0, tone(r[0], 1.15, .20, SOFT, 1.8, .02))
            else:
                for q in r[1:]: add(t0, tone(q+12, .5, .06, SOFT, 5))
            x = np.arange(int(.06*SR))/SR   # 부드러운 셰이커
            add(t0+BEAT/2, .025*np.random.default_rng(i).normal(size=len(x))*np.exp(-x*70))
        if s < 5:   # 까꿍 순간의 '뾰옹'
            x = np.arange(int(.35*SR))/SR; f = 420+900*x/.35
            add(s*SCENE+4*BEAT, .13*np.sin(2*np.pi*np.cumsum(f)/SR)*np.sin(np.pi*x/.35)**2)
    L[:SR*3] += L[n:n+SR*3]; L = L[:n]        # 잔향을 앞으로 이어 붙여 무한 반복
    return (L/np.abs(L).max()*.8*32767).astype("<i2")

def main():
    surf = skia.Surface(W, H); c = surf.getCanvas()
    def raw(t):
        frame(c, t); return surf.toarray(colorType=skia.kRGBA_8888_ColorType)
    if "--still" in sys.argv:
        t, out = sys.argv[-2:]; frame(c, float(t)); surf.makeImageSnapshot().save(out); return
    with tempfile.TemporaryDirectory() as d:
        wav = os.path.join(d, "a.wav")
        with wave.open(wav, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(music().tobytes())
        ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}",
            "-r", str(FPS), "-i", "-", "-i", wav, "-af", "loudnorm=I=-16:TP=-1.5", "-ar", "48000", "-c:v", "libx264", "-preset", "veryfast", "-crf", "17",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-t", str(DUR), sys.argv[2]], stdin=subprocess.PIPE)
        for i in range(round(DUR*FPS)): ff.stdin.write(raw(i/FPS).tobytes())
        ff.stdin.close()
        if ff.wait(): sys.exit("ffmpeg 실패")
if __name__ == "__main__": main()
