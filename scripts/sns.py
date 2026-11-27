#!/usr/bin/env python3
"""AI SNS 編集部の道具箱。

使い方:
  python3 scripts/sns.py check                 設定（環境変数）の確認
  python3 scripts/sns.py render posts/日付      post.json からInstagram画像を作る
  python3 scripts/sns.py post posts/日付        Threads と Instagram に投稿する
  python3 scripts/sns.py insights              過去14日分の数字を data/metrics.csv に記録
  python3 scripts/sns.py refresh-tokens        長期トークンの期限を延ばす
  python3 scripts/sns.py profile-image         プロフィール画像を作る

環境変数:
  THREADS_ACCESS_TOKEN    Threads の長期アクセストークン
  INSTAGRAM_ACCESS_TOKEN  Instagram（Instagramログイン方式）の長期アクセストークン
  GITHUB_REPO             画像を公開するリポジトリ（例: htakimotoai-cmyk/ai-sns）※公開リポジトリ
  DRY_RUN=1               実際には投稿しない（テスト用）
キーの値は絶対に表示しないこと。
"""
import csv
import datetime as dt
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
JST = dt.timezone(dt.timedelta(hours=9))
THREADS_BASE = "https://graph.threads.net/v1.0"
IG_VER = os.environ.get("IG_API_VERSION", "v24.0")
IG_USER = os.environ.get("IG_USER_ID", "17841426127956009")  # @salon_ai_lab
_IG_BASE = None


def ig_base():
    """Instagram のAPIの入口を決める（Instagramログイン型 → Facebook型の順に試す）。"""
    global _IG_BASE
    if _IG_BASE:
        return _IG_BASE
    host = os.environ.get("IG_API_HOST", "").strip()
    cands = [host] if host else ["graph.instagram.com", "graph.facebook.com"]
    last = None
    for h in cands:
        base = "https://%s/%s" % (h, IG_VER)
        try:
            http("GET", "%s/%s" % (base, IG_USER), {"fields": "username", "access_token": token("INSTAGRAM_ACCESS_TOKEN")})
            _IG_BASE = base
            return base
        except RuntimeError as e:
            last = e
    raise RuntimeError("Instagram に接続できません: %s" % last)
HANDLE = os.environ.get("ACCOUNT_HANDLE", "@salon_ai_lab")

FONT_URL = "https://github.com/google/fonts/raw/main/ofl/notosansjp/NotoSansJP%5Bwght%5D.ttf"
FONT_PATH = ROOT / ".cache" / "NotoSansJP.ttf"

# 色（strategy/concept.md）
BG = (15, 27, 45)
BG2 = (23, 40, 66)
ACCENT = (255, 138, 61)
WHITE = (255, 255, 255)
MUTED = (164, 180, 204)
CODE_BG = (8, 14, 24)
W, H = 1080, 1350


def die(msg):
    print("エラー: " + msg, file=sys.stderr)
    sys.exit(1)


# ---------------------------------------------------------------- HTTP
def http(method, url, params=None):
    params = dict(params or {})
    data = None
    if method == "GET":
        if params:
            url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    else:
        data = urllib.parse.urlencode(params).encode()
    req = urllib.request.Request(url, data=data, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")
        # トークンがエラー文に含まれないよう念のため伏せる
        for k in ("THREADS_ACCESS_TOKEN", "INSTAGRAM_ACCESS_TOKEN"):
            v = os.environ.get(k)
            if v:
                body = body.replace(v, "***")
        raise RuntimeError("HTTP %s: %s" % (e.code, body[:800]))


def token(name):
    v = os.environ.get(name, "").strip()
    if not v:
        die(name + " が設定されていません（クラウド環境の環境変数に設定してください）")
    return v


# ---------------------------------------------------------------- check
def cmd_check():
    ok = True
    for k in ("THREADS_ACCESS_TOKEN", "INSTAGRAM_ACCESS_TOKEN", "GITHUB_REPO"):
        has = bool(os.environ.get(k, "").strip())
        print("%-24s %s" % (k, "設定あり" if has else "未設定"))
        ok = ok and has
    if os.environ.get("THREADS_ACCESS_TOKEN"):
        try:
            me = http("GET", THREADS_BASE + "/me", {"fields": "id,username", "access_token": token("THREADS_ACCESS_TOKEN")})
            print("Threads: @%s に接続OK" % me.get("username"))
        except Exception as e:
            ok = False
            print("Threads: 接続失敗 " + str(e))
    if os.environ.get("INSTAGRAM_ACCESS_TOKEN"):
        try:
            base = ig_base()
            me = http("GET", "%s/%s" % (base, IG_USER), {"fields": "username", "access_token": token("INSTAGRAM_ACCESS_TOKEN")})
            print("Instagram: @%s に接続OK（%s）" % (me.get("username"), base.split("/")[2]))
        except Exception as e:
            ok = False
            print("Instagram: 接続失敗 " + str(e))
    if (ROOT / "STOP").exists():
        print("STOP ファイルがあります（停止中）")
    sys.exit(0 if ok else 1)


# ---------------------------------------------------------------- render
def ensure_font():
    if FONT_PATH.exists() and FONT_PATH.stat().st_size > 100000:
        return FONT_PATH
    FONT_PATH.parent.mkdir(parents=True, exist_ok=True)
    print("フォントを取得中…")
    urllib.request.urlretrieve(FONT_URL, FONT_PATH)
    return FONT_PATH


def font(size, weight=500):
    from PIL import ImageFont
    f = ImageFont.truetype(str(ensure_font()), size)
    try:
        f.set_variation_by_axes([weight])
    except Exception:
        pass
    return f


NO_START = set("、。，．・：；？！ー）」』】〕〉》”’ゃゅょっぁぃぅぇぉャュョッァィゥェォ,.!?)]}:;")


def wrap(draw, text, fnt, max_w):
    """日本語向けの1文字単位の折り返し（簡単な行頭禁則つき）。"""
    lines = []
    for para in str(text).split("\n"):
        line = ""
        for ch in para:
            if draw.textlength(line + ch, font=fnt) <= max_w or not line:
                line += ch
            elif ch in NO_START:
                line += ch  # 句読点は前の行にぶら下げる
            else:
                # 英単語の途中で切らない
                if ch.isascii() and ch.isalnum() and line and line[-1].isascii() and line[-1].isalnum():
                    i = len(line)
                    while i > 0 and line[i - 1].isascii() and line[i - 1].isalnum():
                        i -= 1
                    if 0 < i < len(line):
                        lines.append(line[:i])
                        line = line[i:] + ch
                        continue
                lines.append(line)
                line = ch
        lines.append(line)
    return lines


def fit_text(draw, text, max_w, max_h, size, min_size, weight, spacing=1.45):
    while True:
        f = font(size, weight)
        lines = wrap(draw, text, f, max_w)
        lh = int(size * spacing)
        if len(lines) * lh <= max_h or size <= min_size:
            return f, lines, lh, len(lines) * lh > max_h
        size -= 2


def draw_block(draw, x, y, lines, f, lh, fill):
    for ln in lines:
        draw.text((x, y), ln, font=f, fill=fill)
        y += lh
    return y


def base_canvas(page, total, kicker=None):
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    # 背景の斜めの帯と点（電子基板っぽい飾り）
    d.polygon([(W, 0), (W, 420), (560, 0)], fill=BG2)
    for i in range(6):
        cx, cy = W - 80 - i * 46, 70 + (i % 2) * 18
        d.ellipse((cx - 5, cy - 5, cx + 5, cy + 5), fill=ACCENT if i == 0 else MUTED)
    d.rectangle((0, 0, 14, H), fill=ACCENT)
    # フッター
    ff = font(28, 500)
    d.text((80, H - 90), HANDLE, font=ff, fill=MUTED)
    pg = "%d / %d" % (page, total)
    d.text((W - 80 - d.textlength(pg, font=ff), H - 90), pg, font=ff, fill=MUTED)
    if kicker:
        kf = font(32, 700)
        tw = d.textlength(kicker, font=kf)
        d.rounded_rectangle((80, 96, 80 + tw + 44, 150), radius=27, fill=ACCENT)
        d.text((102, 104), kicker, font=kf, fill=BG)
    return img, d


def render_slide(s, page, total, series):
    t = s.get("type", "point")
    warn = []
    if t == "cover":
        img, d = base_canvas(page, total, s.get("kicker") or series)
        f, lines, lh, over = fit_text(d, s.get("title", ""), W - 160, 620, 104, 64, 800, 1.32)
        y = 330
        y = draw_block(d, 80, y, lines, f, lh, WHITE)
        d.rectangle((80, y + 30, 240, y + 40), fill=ACCENT)
        if s.get("sub"):
            sf, sl, slh, o2 = fit_text(d, s["sub"], W - 160, 220, 48, 34, 500)
            draw_block(d, 80, y + 80, sl, sf, slh, MUTED)
            over = over or o2
        sw = "スワイプ →"
        swf = font(36, 700)
        d.text((W - 80 - d.textlength(sw, font=swf), H - 190), sw, font=swf, fill=ACCENT)
    elif t == "end":
        img, d = base_canvas(page, total)
        f, lines, lh, over = fit_text(d, s.get("title", ""), W - 160, 500, 88, 56, 800, 1.35)
        y = 420
        y = draw_block(d, 80, y, lines, f, lh, WHITE)
        if s.get("sub"):
            sf, sl, slh, o2 = fit_text(d, s["sub"], W - 160, 200, 44, 32, 500)
            draw_block(d, 80, y + 50, sl, sf, slh, ACCENT)
            over = over or o2
        tf = font(34, 500)
        d.text((80, H - 230), "フォローすると毎日1つ、AIの使い方が届きます", font=tf, fill=MUTED)
    else:
        img, d = base_canvas(page, total, series)
        y = 300 if t == "point" else 240
        if s.get("no"):
            nf = font(150, 800)
            d.text((80, y - 30), s["no"], font=nf, fill=ACCENT)
            y += 190
        f, lines, lh, over = fit_text(d, s.get("title", ""), W - 160, 280, 80, 50, 800, 1.3)
        y = draw_block(d, 80, y, lines, f, lh, WHITE) + 40
        room = H - 140 - y
        if t == "steps":
            items = s.get("items", [])[:6]
            size = 52
            while True:
                bf = font(size, 500)
                blocks = [wrap(d, it, bf, W - 260) for it in items]
                lhh = int(size * 1.45)
                need = sum(len(b) * lhh + 34 for b in blocks)
                if need <= room or size <= 30:
                    break
                size -= 2
            over = over or need > room
            for i, b in enumerate(blocks, 1):
                d.ellipse((80, y + 4, 140, y + 64), fill=ACCENT)
                n = str(i)
                cf = font(36, 800)
                d.text((110 - d.textlength(n, font=cf) / 2, y + 10), n, font=cf, fill=BG)
                y = draw_block(d, 170, y + 6, b, bf, lhh, WHITE) + 34
        elif t == "code":
            code = s.get("code", "")
            note = s.get("note", "")
            cf = font(48, 500)
            clines = []
            for ln in code.split("\n"):
                clines += wrap(d, ln, cf, W - 240) or [""]
            clh = 72
            box_h = len(clines) * clh + 60
            d.rounded_rectangle((80, y, W - 80, y + box_h), radius=24, fill=CODE_BG)
            for i, c in enumerate((ACCENT, MUTED, MUTED)):
                d.ellipse((110 + i * 30, y + 22, 126 + i * 30, y + 38), fill=c)
            cy = y + 56
            for ln in clines:
                d.text((120, cy), ln, font=cf, fill=(230, 237, 247))
                cy += clh
            y += box_h + 36
            if note:
                nf, nl, nlh, o2 = fit_text(d, note, W - 160, H - 140 - y, 48, 32, 500, 1.6)
                draw_block(d, 80, y, nl, nf, nlh, MUTED)
                over = over or o2
            over = over or y > H - 140
        else:  # point
            bf, bl, blh, o2 = fit_text(d, s.get("body", ""), W - 160, room, 54, 34, 500, 1.65)
            draw_block(d, 80, y, bl, bf, blh, (226, 232, 242))
            over = over or o2
    if over:
        warn.append("スライド%d: 文字が多すぎて枠に収まりません。文を短くしてください" % page)
    return img, warn


def cmd_render(post_dir):
    pdir = (ROOT / post_dir).resolve()
    post = json.loads((pdir / "post.json").read_text(encoding="utf-8"))
    slides = post["instagram"]["slides"]
    if not 2 <= len(slides) <= 10:
        die("スライドは2〜10枚にしてください（今 %d 枚）" % len(slides))
    out = pdir / "img"
    out.mkdir(exist_ok=True)
    for old in out.glob("*.jpg"):
        old.unlink()
    warns = []
    for i, s in enumerate(slides, 1):
        img, w = render_slide(s, i, len(slides), post.get("series", ""))
        img.save(out / ("%02d.jpg" % i), "JPEG", quality=92)
        warns += w
    print("%d 枚の画像を作りました: %s" % (len(slides), out.relative_to(ROOT)))
    for w in warns:
        print("注意: " + w)
    sys.exit(2 if warns else 0)


def cmd_profile_image():
    from PIL import Image, ImageDraw
    S = 1080
    img = Image.new("RGB", (S, S), BG)
    d = ImageDraw.Draw(img)
    d.ellipse((90, 90, S - 90, S - 90), fill=BG2)
    # 回路のような線
    for (x1, y1, x2, y2) in [(200, 250, 420, 250), (660, 250, 880, 250), (200, 880, 420, 880), (660, 880, 880, 880)]:
        d.line((x1, y1, x2, y2), fill=MUTED, width=10)
        d.ellipse((x1 - 18, y1 - 18, x1 + 18, y1 + 18), fill=ACCENT)
    tf = font(300, 900)
    t = "AI"
    d.text(((S - d.textlength(t, font=tf)) / 2, 290), t, font=tf, fill=WHITE)
    lf = font(84, 800)
    lab = "LAB"
    d.text(((S - d.textlength(lab, font=lf)) / 2, 690), lab, font=lf, fill=ACCENT)
    out = ROOT / "profile" / "icon.jpg"
    out.parent.mkdir(exist_ok=True)
    img.save(out, "JPEG", quality=95)
    print("プロフィール画像: " + str(out.relative_to(ROOT)))


# ---------------------------------------------------------------- post
def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT)] + list(args)).decode().strip()


def image_urls(pdir, n):
    repo = os.environ.get("GITHUB_REPO", "").strip()
    if not repo:
        die("GITHUB_REPO が未設定です")
    rel = pdir.relative_to(ROOT).as_posix()
    if git("status", "--porcelain", "--", rel):
        die("画像が commit されていません。先に commit と push をしてください")
    sha = git("rev-parse", "HEAD")
    base = os.environ.get("IMAGE_BASE_URL", "https://raw.githubusercontent.com/%s/%s" % (repo, sha))
    urls = ["%s/%s/img/%02d.jpg" % (base, rel, i) for i in range(1, n + 1)]
    # 公開URLで見られるか確認（push 直後は少し待つ）
    for attempt in range(10):
        try:
            with urllib.request.urlopen(urllib.request.Request(urls[0], method="HEAD"), timeout=30) as r:
                if r.status == 200:
                    return urls
        except Exception:
            pass
        time.sleep(6)
    die("画像の公開URLにアクセスできません。push 済みか、リポジトリが公開になっているか確認してください: " + urls[0])


def wait_ig_container(cid, tk):
    for _ in range(30):
        st = http("GET", "%s/%s" % (ig_base(), cid), {"fields": "status_code", "access_token": tk}).get("status_code")
        if st == "FINISHED":
            return
        if st in ("ERROR", "EXPIRED"):
            raise RuntimeError("Instagram の処理に失敗しました: " + str(st))
        time.sleep(5)
    raise RuntimeError("Instagram の処理がタイムアウトしました")


def post_instagram(pdir, post):
    tk = token("INSTAGRAM_ACCESS_TOKEN")
    n = len(post["instagram"]["slides"])
    urls = image_urls(pdir, n)
    caption = post["instagram"]["caption"]
    ai_label = os.environ.get("IG_AI_LABEL", "1") == "1"

    def create(params):
        p = dict(params, access_token=tk)
        if ai_label:
            try:
                return http("POST", "%s/%s/media" % (ig_base(), IG_USER), dict(p, is_ai_generated="true"))["id"]
            except RuntimeError as e:
                if "is_ai_generated" not in str(e):
                    raise
        return http("POST", "%s/%s/media" % (ig_base(), IG_USER), p)["id"]

    children = []
    for u in urls:
        children.append(create({"image_url": u, "is_carousel_item": "true"}))
    for c in children:
        wait_ig_container(c, tk)
    cid = create({"media_type": "CAROUSEL", "children": ",".join(children), "caption": caption})
    wait_ig_container(cid, tk)
    mid = http("POST", "%s/%s/media_publish" % (ig_base(), IG_USER), {"creation_id": cid, "access_token": tk})["id"]
    link = http("GET", "%s/%s" % (ig_base(), mid), {"fields": "permalink", "access_token": tk}).get("permalink")
    return {"id": mid, "permalink": link}


def post_threads(post):
    tk = token("THREADS_ACCESS_TOKEN")
    text = post["threads"]["text"]
    if len(text) > 500:
        die("Threads の本文が500字を超えています（%d字）" % len(text))
    cid = http("POST", THREADS_BASE + "/me/threads", {"media_type": "TEXT", "text": text, "access_token": tk})["id"]
    time.sleep(5)
    mid = None
    for _ in range(6):
        try:
            mid = http("POST", THREADS_BASE + "/me/threads_publish", {"creation_id": cid, "access_token": tk})["id"]
            break
        except RuntimeError:
            time.sleep(10)
    if not mid:
        raise RuntimeError("Threads の公開に失敗しました")
    link = http("GET", "%s/%s" % (THREADS_BASE, mid), {"fields": "permalink", "access_token": tk}).get("permalink")
    return {"id": mid, "permalink": link}


def cmd_post(post_dir):
    if (ROOT / "STOP").exists():
        die("STOP ファイルがあるため投稿しません")
    pdir = (ROOT / post_dir).resolve()
    pj = pdir / "post.json"
    post = json.loads(pj.read_text(encoding="utf-8"))
    post.setdefault("published", {})
    dry = os.environ.get("DRY_RUN") == "1"
    errors = []
    for name, fn in (("threads", lambda: post_threads(post)), ("instagram", lambda: post_instagram(pdir, post))):
        if post["published"].get(name):
            print("%s: 投稿済みのためスキップ" % name)
            continue
        if dry:
            print("%s: DRY_RUN のため投稿しません" % name)
            continue
        try:
            res = fn()
            res["at"] = dt.datetime.now(JST).isoformat(timespec="seconds")
            post["published"][name] = res
            print("%s: 投稿しました %s" % (name, res.get("permalink")))
        except Exception as e:
            errors.append("%s: %s" % (name, e))
            print("%s: 失敗 %s" % (name, e), file=sys.stderr)
        pj.write_text(json.dumps(post, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    sys.exit(1 if errors else 0)


# ---------------------------------------------------------------- insights
def metric_values(resp):
    out = {}
    for m in resp.get("data", []):
        v = None
        if "total_value" in m:
            v = m["total_value"].get("value")
        elif m.get("values"):
            v = m["values"][-1].get("value")
        out[m["name"]] = v
    return out


def safe_insights(base, mid, metrics, tk):
    try:
        return metric_values(http("GET", "%s/%s/insights" % (base, mid), {"metric": ",".join(metrics), "access_token": tk}))
    except RuntimeError:
        res = {}
        for m in metrics:  # 1つずつ取り直す（使えない指標が混ざっていても他は取る）
            try:
                res.update(metric_values(http("GET", "%s/%s/insights" % (base, mid), {"metric": m, "access_token": tk})))
            except RuntimeError:
                pass
        return res


def cmd_insights():
    today = dt.datetime.now(JST).date()
    path = ROOT / "data" / "metrics.csv"
    path.parent.mkdir(exist_ok=True)
    fields = ["collected", "post_date", "platform", "series", "title", "views", "reach", "likes",
              "replies", "reposts", "quotes", "shares", "saved", "comments"]
    rows = []
    for pj in sorted((ROOT / "posts").glob("*/post.json")):
        post = json.loads(pj.read_text(encoding="utf-8"))
        try:
            pdate = dt.date.fromisoformat(post["date"])
        except Exception:
            continue
        if (today - pdate).days > 14:
            continue
        pub = post.get("published", {})
        if pub.get("threads") and os.environ.get("THREADS_ACCESS_TOKEN"):
            v = safe_insights(THREADS_BASE, pub["threads"]["id"],
                              ["views", "likes", "replies", "reposts", "quotes", "shares"], token("THREADS_ACCESS_TOKEN"))
            rows.append(dict(v, platform="threads"))
            rows[-1].update(post_date=post["date"], series=post.get("series", ""), title=post.get("title", ""))
        if pub.get("instagram") and os.environ.get("INSTAGRAM_ACCESS_TOKEN"):
            v = safe_insights(ig_base(), pub["instagram"]["id"],
                              ["views", "reach", "likes", "comments", "saved", "shares"], token("INSTAGRAM_ACCESS_TOKEN"))
            rows.append(dict(v, platform="instagram"))
            rows[-1].update(post_date=post["date"], series=post.get("series", ""), title=post.get("title", ""))
    new = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        if new:
            w.writeheader()
        for r in rows:
            r["collected"] = today.isoformat()
            w.writerow(r)
    print("%d 件の数字を記録しました（data/metrics.csv）" % len(rows))


def cmd_refresh():
    for name, url, grant in (
        ("THREADS_ACCESS_TOKEN", "https://graph.threads.net/refresh_access_token", "th_refresh_token"),
        ("INSTAGRAM_ACCESS_TOKEN", "https://graph.instagram.com/refresh_access_token", "ig_refresh_token"),  # 無期限キーなら失敗しても問題なし
    ):
        old = os.environ.get(name, "").strip()
        if not old:
            print("%s: 未設定のためスキップ" % name)
            continue
        try:
            r = http("GET", url, {"grant_type": grant, "access_token": old})
            days = int(r.get("expires_in", 0)) // 86400
            same = r.get("access_token") == old
            print("%s: 延長しました（残り約%d日）%s" % (name, days, "" if same else "※新しいトークンが発行されました。環境変数の更新が必要です"))
        except Exception as e:
            print("%s: 延長に失敗 %s" % (name, e))


def main():
    a = sys.argv[1:]
    if not a:
        print(__doc__)
        return
    c = a[0]
    if c == "check":
        cmd_check()
    elif c == "render" and len(a) > 1:
        cmd_render(a[1])
    elif c == "post" and len(a) > 1:
        cmd_post(a[1])
    elif c == "insights":
        cmd_insights()
    elif c == "refresh-tokens":
        cmd_refresh()
    elif c == "profile-image":
        cmd_profile_image()
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
