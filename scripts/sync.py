import html
import json
import os
import random
import re
import shutil
import sys
from datetime import datetime
from urllib.parse import quote
from xml.sax.saxutils import escape as xml_escape

POSTS_DIR = './posts'
TAGS_DIR = './tags'
README_TEMPLATE = './README.template.md'
README_OUTPUT = './README.md'
MASCOTS_DIR = './assets/mascots'
ASSETS_DIR = './assets'
PUBLIC_DIR = './public'
TRAFFIC_FILE = './data/traffic.json'
SITE_BASE = 'https://hanalice.github.io/hanalice'
BASE_PATH = '/hanalice'
SITE_TITLE = 'hanalice'
# 导航品牌名。站点标题仍用仓库名 hanalice，避免和 README 里的人名大小写混用。
SITE_BRAND = 'Hanalice'
# 与 README.template.md 抬头两行保持一致。GitHub Bio 不在这里维护。
SITE_IDENTITY = 'Frontend Tech Lead & TPM · 12+ yrs in software'
SITE_FOCUS = (
    'Now writing field notes on AI integration, governance & Agent / MCP protocol edges'
    ' — tool calling, sessions & auth.'
)
SITE_DESCRIPTION = f'{SITE_IDENTITY}. {SITE_FOCUS}'
# README「Latest Stream」区块展示的最新博文数量。
README_LATEST_POSTS = 5
# Giscus stores one GitHub Discussion per post under this category.
GISCUS_REPO = 'hanalice/hanalice'
GISCUS_REPO_ID = 'R_kgDOSm8Pbg'
GISCUS_CATEGORY = 'Announcements'
GISCUS_CATEGORY_ID = 'DIC_kwDOSm8Pbs4DHVjh'
TOP_TAG_FILTERS = 12  # homepage filter chips: top N tags by post count
MAX_CARD_TAGS = 3  # index cards: show at most N chips, then +N


# 标签规范名：官方专名优先；没有单一官方大小写的通用词沿用站内已有写法。
# 键一律小写。optionalDependencies 同时接受连字符写法。
_TAG_CANONICAL = {
    'agent': 'Agent',
    'mcp': 'MCP',
    'reliability': 'Reliability',
    'streamable-http': 'Streamable-HTTP',
    'sse': 'SSE',
    'stdio': 'stdio',
    'list_changed': 'list_changed',
    'python-sdk': 'Python-SDK',
    'http': 'HTTP',
    'json-rpc': 'JSON-RPC',
    'vite': 'Vite',
    'rolldown': 'Rolldown',
    'rspack': 'Rspack',
    'pnpm': 'pnpm',
    'ci': 'CI',
    'optional-dependencies': 'optionalDependencies',
    'optionaldependencies': 'optionalDependencies',
}


def _parse_tags(raw):
    """Parse frontmatter tags from `a, b` or YAML `[a, b]` lists, then canonicalize."""
    text = (raw or '').strip()
    if len(text) >= 2 and text[0] == '[' and text[-1] == ']':
        text = text[1:-1].strip()
    tags = []
    seen = set()
    for item in text.split(','):
        name = item.strip()
        if not name:
            continue
        key = name.lower()
        if key in seen:
            continue
        seen.add(key)
        tags.append(_TAG_CANONICAL.get(key, name))
    return tags


def parse_post(file_path):
    with open(file_path, 'r', encoding='utf-8') as f:
        content = f.read()

    meta = {}
    lines = content.split('\n')
    body = content
    if lines and lines[0].strip() == '---':
        try:
            end = lines[1:].index('---') + 1
        except ValueError:
            print(f"Warning: unclosed frontmatter in {file_path}, skipping.")
            return None
        for line in lines[1:end]:
            if ':' in line:
                key, val = line.split(':', 1)
                val = val.strip()
                if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
                    quote = val[0]
                    val = val[1:-1]
                    if quote == '"':
                        val = val.replace('\\"', '"')
                meta[key.strip().lower()] = val
        body = '\n'.join(lines[end + 1 :])

    if 'title' not in meta:
        print(f"Warning: missing 'title' in {file_path}, skipping.")
        return None
    if 'date' not in meta:
        print(f"Warning: missing 'date' in {file_path}, skipping.")
        return None

    description = meta.get('description', '').strip()
    if not description:
        description = _first_paragraph_excerpt(body)

    basename = os.path.splitext(os.path.basename(file_path))[0]

    return {
        'title': meta['title'],
        'date': meta['date'],
        'tags': _parse_tags(meta.get('tags', '')),
        'path': file_path,
        'description': description,
        'body': body,
        'basename': basename,
    }


def _first_paragraph_excerpt(body, limit=160):
    """Take the first non-empty paragraph of prose (skip headings/code fences)."""
    text = body.strip()
    if not text:
        return SITE_DESCRIPTION
    # Drop fenced code blocks so we don't excerpt code.
    text = re.sub(r'```.*?```', '', text, flags=re.DOTALL)
    paragraphs = re.split(r'\n\s*\n', text)
    for para in paragraphs:
        raw = para.strip()
        if not raw:
            continue
        # Skip ATX heading lines and hr markers; keep remaining prose in the block.
        lines = []
        for ln in raw.split('\n'):
            s = ln.strip()
            if not s:
                continue
            if re.match(r'^#+\s+', s):
                continue
            if re.match(r'^---+$', s) or re.match(r'^\*\*\*+$', s):
                continue
            lines.append(s)
        if not lines:
            continue
        cleaned = ' '.join(lines)
        cleaned = re.sub(r'[*_`>#\[\]\(\)!]', '', cleaned)
        cleaned = re.sub(r'\s+', ' ', cleaned).strip()
        if cleaned and not cleaned.startswith('|'):
            if len(cleaned) > limit:
                return cleaned[: limit - 1].rstrip() + '…'
            return cleaned
    return SITE_DESCRIPTION


def _estimate_reading_minutes(body):
    """Estimate reading time: CJK ~400 chars/min, Latin ~200 wpm."""
    if not body or not str(body).strip():
        return 1
    text = re.sub(r'```.*?```', '', body, flags=re.DOTALL)
    cjk = len(re.findall(r'[\u4e00-\u9fff\u3400-\u4dbf]', text))
    latin = re.sub(r'[\u4e00-\u9fff\u3400-\u4dbf]+', ' ', text)
    words = len(re.findall(r'[A-Za-z0-9_]+', latin))
    minutes = (cjk / 400.0) + (words / 200.0)
    return max(1, int(round(minutes)))


def _heading_plain_text(inner_html):
    text = re.sub(r'<[^>]+>', '', inner_html)
    return html.unescape(text).strip()


def _slugify_heading(text, used):
    """Build a URL-safe id from heading text; ensure uniqueness in used set."""
    raw = text.strip().lower()
    raw = re.sub(r'[^\w\u4e00-\u9fff\- ]+', '', raw, flags=re.UNICODE)
    raw = re.sub(r'\s+', '-', raw).strip('-')
    if not raw:
        raw = 'section'
    base = raw
    n = 2
    while raw in used:
        raw = f'{base}-{n}'
        n += 1
    used.add(raw)
    return raw


def _inject_heading_ids_and_build_toc(content_html):
    """Inject ids on H2/H3 and return (html, toc_items).

    toc_items: list of dicts with keys level (2|3), id, text, number (H2 only).
    """
    used = set()
    # Preserve existing ids if present
    for m in re.finditer(r'<h([23])\b[^>]*\bid=["\']([^"\']+)["\']', content_html, flags=re.I):
        used.add(m.group(2))

    toc = []
    h2_num = 0

    def repl(match):
        nonlocal h2_num
        tag = match.group(1).lower()
        attrs = match.group(2) or ''
        inner = match.group(3)
        level = int(tag)
        plain = _heading_plain_text(inner)
        id_m = re.search(r'\bid=["\']([^"\']+)["\']', attrs, flags=re.I)
        if id_m:
            hid = id_m.group(1)
            used.add(hid)
            new_attrs = attrs
        else:
            hid = _slugify_heading(plain, used)
            new_attrs = (attrs + f' id="{html.escape(hid, quote=True)}"').rstrip()
        if level == 2:
            h2_num += 1
            toc.append({'level': 2, 'id': hid, 'text': plain, 'number': h2_num})
        else:
            toc.append({'level': 3, 'id': hid, 'text': plain, 'number': None})
        return f'<h{level}{new_attrs}>{inner}</h{level}>'

    new_html = re.sub(
        r'<h([23])(\s[^>]*)?>(.*?)</h\1>',
        repl,
        content_html,
        flags=re.IGNORECASE | re.DOTALL,
    )
    return new_html, toc


_NUMBERED_HEADING_RE = re.compile(r'^\d+[.)、]\s*')
_EMDASH_PREFIX_RE = re.compile(r'^[—–-]\s*')


def _toc_display_label(item):
    """Build TOC label without duplicating existing numbering / em-dash prefixes."""
    text = item['text']
    if item['level'] == 2:
        if _NUMBERED_HEADING_RE.match(text):
            return text
        return f'{item["number"]}. {text}'
    # H3: keep — prefix without duplicating
    if _EMDASH_PREFIX_RE.match(text):
        return text
    return f'— {text}'


def _toc_html(toc_items):
    if not toc_items:
        return ''
    lis = []
    for item in toc_items:
        href = html.escape('#' + item['id'])
        display = html.escape(_toc_display_label(item))
        cls = 'toc-h2' if item['level'] == 2 else 'toc-h3'
        lis.append(
            f'<li class="{cls}"><a href="{href}">{display}</a></li>'
        )
    return (
        '<nav class="toc" aria-label="本文目录">\n'
        '<p class="toc-title">本文目录</p>\n'
        '<ol class="toc-list">\n'
        + '\n'.join(lis)
        + '\n</ol>\n'
        '</nav>'
    )


_TOC_SPY_SCRIPT = """<script>
(function () {
  var links = Array.prototype.slice.call(document.querySelectorAll('.toc a[href^="#"]'));
  if (!links.length || !('IntersectionObserver' in window)) return;
  var map = {};
  links.forEach(function (a) {
    var id = decodeURIComponent(a.getAttribute('href').slice(1));
    if (id) map[id] = a;
  });
  var headings = Object.keys(map).map(function (id) { return document.getElementById(id); }).filter(Boolean);
  if (!headings.length) return;
  var activeId = null;
  function setActive(id) {
    if (id === activeId) return;
    activeId = id;
    links.forEach(function (a) { a.classList.remove('active'); });
    if (id && map[id]) map[id].classList.add('active');
  }
  var observer = new IntersectionObserver(function (entries) {
    var visible = entries.filter(function (e) { return e.isIntersecting; })
      .sort(function (a, b) { return a.boundingClientRect.top - b.boundingClientRect.top; });
    if (visible.length) setActive(visible[0].target.id);
  }, { rootMargin: '-20% 0px -65% 0px', threshold: [0, 1] });
  headings.forEach(function (h) { observer.observe(h); });
})();
</script>"""


def generate_tag_pages(all_tags, posts):
    if not all_tags:
        print("No tags found; skipping tag page generation to preserve existing files.")
        return

    if not os.path.exists(TAGS_DIR):
        os.makedirs(TAGS_DIR)

    for f in os.listdir(TAGS_DIR):
        if f.endswith('.md'):
            os.remove(os.path.join(TAGS_DIR, f))

    for tag, count in all_tags.items():
        tag_posts = [p for p in posts if tag in p['tags']]
        tag_posts.sort(key=lambda x: x['date'], reverse=True)

        content = f"# Posts Tagged With: #{tag}\n\n"
        content += f"Total: {count} posts\n\n"
        content += "---\n\n"
        for p in tag_posts:
            rel_path = '../' + p['path'].removeprefix('./')
            content += f"- [{p['date']}] [{p['title']}]({rel_path})\n"

        content += "\n---\n[← Back to Home](../README.md)"

        tag_file = os.path.join(TAGS_DIR, f"{tag}.md")
        with open(tag_file, 'w', encoding='utf-8') as f:
            f.write(content)
    print(f"Generated {len(all_tags)} tag pages in {TAGS_DIR}")


def _load_json_object(path):
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _format_count(n):
    return f'{int(n):,}'


def _repo_views_total():
    repo = _load_json_object(TRAFFIC_FILE).get('repo') or {}
    return int(repo.get('total_count') or 0)


def _site_views_total():
    site = _load_json_object(TRAFFIC_FILE).get('site') or {}
    unique = int(site.get('count_unique') or 0)
    return unique if unique else int(site.get('count') or 0)


def _goatcounter_code():
    """GoatCounter site code comes from env GOATCOUNTER_CODE (Actions variable)."""
    raw = (os.environ.get('GOATCOUNTER_CODE') or '').strip()
    if not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', raw):
        return ''
    return raw


def _site_views_footer_html():
    """Pages footer: site UV only (not GitHub repo traffic)."""
    code = _goatcounter_code()
    if not code:
        return ''
    baked = _format_count(_site_views_total())
    stats = html.escape(f'https://{code}.goatcounter.com')
    return (
        f'  <p class="site-views">Site views: <span id="site-view-count">{html.escape(baked)}</span>'
        f' &middot; <a href="{stats}" rel="noopener noreferrer" target="_blank">stats</a></p>'
    )


def _goatcounter_snippet():
    """Count script + live TOTAL.json refresh. Localhost is ignored by GoatCounter."""
    code = _goatcounter_code()
    if not code:
        return ''
    origin = html.escape(code, quote=True)
    count_url = html.escape(f'https://{code}.goatcounter.com/count', quote=True)
    total_url = html.escape(f'https://{code}.goatcounter.com/counter/TOTAL.json', quote=True)
    return (
        f'<script data-goatcounter="{count_url}" async src="https://gc.zgo.at/count.js"></script>\n'
        '<script>\n'
        '(function () {\n'
        f'  var url = "{total_url}";\n'
        '  fetch(url).then(function (r) { return r.json(); }).then(function (d) {\n'
        '    var el = document.getElementById("site-view-count");\n'
        '    if (!el) return;\n'
        '    var n = d.count_unique || d.count;\n'
        '    if (n) el.textContent = n;\n'
        '  }).catch(function () {});\n'
        '})();\n'
        '</script>\n'
        f'<noscript><img src="https://{origin}.goatcounter.com/count?p=/hanalice/" alt=""></noscript>'
    )


def _inject_section(content, start_marker, end_marker, body):
    before, rest = content.split(start_marker, 1)
    _, after = rest.split(end_marker, 1)
    return before + start_marker + '\n' + body + '\n' + end_marker + after


def _readme_post_url(post):
    """Latest Stream 链到 GitHub Pages 上的文章页。"""
    basename = post.get('basename') or os.path.splitext(os.path.basename(post['path']))[0]
    return _site_url(f'posts/{basename}.html')


def update_readme(posts, all_tags, daily_mascot=None):
    if not os.path.exists(README_TEMPLATE):
        sys.exit(f"Error: {README_TEMPLATE} not found.")

    with open(README_TEMPLATE, 'r', encoding='utf-8') as f:
        readme_content = f.read()

    if posts:
        post_list_str = '\n'.join(
            [
                f"- [{p['date']}] [{p['title']}]({_readme_post_url(p)})"
                for p in posts[:README_LATEST_POSTS]
            ]
        )
    else:
        post_list_str = "*暂时没有发布的博文，请在 /posts 目录下添加 Markdown 文件后自动同步。*"

    readme_content = _inject_section(
        readme_content,
        '<!-- BLOG-POST-LIST:START -->',
        '<!-- BLOG-POST-LIST:END -->',
        post_list_str,
    )

    # TAG-CLOUD 区块为可选：模板移除该区块时跳过注入（标签页仍由 generate_tag_pages 生成）。
    if '<!-- TAG-CLOUD:START -->' in readme_content:
        if all_tags:
            tag_cloud_str = ' '.join(
                [f"[`#{tag}({count})`](./tags/{tag}.md)" for tag, count in sorted(all_tags.items())]
            )
        else:
            tag_cloud_str = "*暂无分类*"

        readme_content = _inject_section(
            readme_content,
            '<!-- TAG-CLOUD:START -->',
            '<!-- TAG-CLOUD:END -->',
            tag_cloud_str,
        )

    now_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    readme_content = readme_content.replace('{{LAST_SYNC}}', now_str)
    readme_content = readme_content.replace('{{REPO_VIEWS}}', _format_count(_repo_views_total()))
    readme_content = readme_content.replace('{{SITE_VIEWS}}', _format_count(_site_views_total()))

    fallback_mascot = os.path.join(MASCOTS_DIR, 'default_mascot.png')
    readme_content = readme_content.replace('{{DAILY_MASCOT}}', daily_mascot or fallback_mascot)

    with open(README_OUTPUT, 'w', encoding='utf-8') as f:
        f.write(readme_content)
    print(f"Successfully updated {README_OUTPUT}")


def rotate_mascot():
    if os.environ.get('SYNC_SKIP_MASCOT') == '1':
        if os.path.isdir(MASCOTS_DIR):
            for name in os.listdir(MASCOTS_DIR):
                if name.startswith('daily.'):
                    return os.path.join(MASCOTS_DIR, name)
        return None
    if not os.path.exists(MASCOTS_DIR):
        print("Mascots directory not found.")
        return None

    mascots = [
        f for f in os.listdir(MASCOTS_DIR)
        if f.endswith(('.gif', '.png', '.jpg', '.webp'))
        and not f.startswith('daily.')
        and f != 'default_mascot.png'
    ]
    if not mascots:
        print("No mascots found in directory.")
        return None

    chosen = random.choice(mascots)
    ext = os.path.splitext(chosen)[1]
    daily_name = 'daily' + ext
    dst = os.path.join(MASCOTS_DIR, daily_name)

    for f in os.listdir(MASCOTS_DIR):
        if f.startswith('daily.') and f != daily_name:
            os.remove(os.path.join(MASCOTS_DIR, f))

    shutil.copy(os.path.join(MASCOTS_DIR, chosen), dst)
    print(f"Updated mascot to: {chosen}")
    return dst


# ── GitHub Pages static export ───────────────────────────────────────────────


def _markdown_to_html(text):
    try:
        import markdown
    except ImportError:
        return '<pre>' + html.escape(text) + '</pre>'

    extensions = []
    for ext in ('fenced_code', 'tables'):
        try:
            markdown.markdown('x', extensions=[ext])
            extensions.append(ext)
        except Exception:
            pass
    return markdown.markdown(text, extensions=extensions)


def _site_url(path=''):
    """Absolute site URL for path under the project (no leading slash needed)."""
    path = path.lstrip('/')
    if not path:
        return SITE_BASE + '/'
    return SITE_BASE.rstrip('/') + '/' + path


def _href(path):
    """Root-relative URL under BASE_PATH."""
    path = path.lstrip('/')
    if not path:
        return BASE_PATH + '/'
    return BASE_PATH.rstrip('/') + '/' + path


def _rewrite_relative_urls(fragment):
    """Prefix relative src/href so assets work under /hanalice/."""

    def repl(match):
        attr = match.group(1)
        quote = match.group(2)
        url = match.group(3)
        if not url or url.startswith(
            ('http://', 'https://', '//', '#', 'mailto:', 'data:', 'javascript:')
        ):
            return match.group(0)
        # Absolute-from-root paths: /assets/foo → /hanalice/assets/foo
        if url.startswith('/'):
            if url.startswith(BASE_PATH + '/') or url == BASE_PATH:
                return match.group(0)
            return f'{attr}={quote}{BASE_PATH}{url}{quote}'
        # Relative: resolve against site root (posts live under public/posts/)
        # ../assets/x → assets/x; ./foo → foo; assets/x stays
        cleaned = url
        while cleaned.startswith('../'):
            cleaned = cleaned[3:]
        if cleaned.startswith('./'):
            cleaned = cleaned[2:]
        return f'{attr}={quote}{_href(cleaned)}{quote}'

    return re.sub(
        r'''\b(src|href)=(["'])([^"']+)\2''',
        repl,
        fragment,
        flags=re.IGNORECASE,
    )


def _sibling_post_md_name(path):
    """Return the sibling post filename if path is `<name>.md` or `./<name>.md`."""
    m = re.fullmatch(r'(?:\./)?([^/]+\.md)', path, flags=re.IGNORECASE)
    if not m:
        return None
    return m.group(1)


def _rewrite_internal_post_md_path(path):
    """Map an internal post .md path to the GitHub Pages .html path.

    Handles posts/*.md (with optional ./, ../, /, or /hanalice/ prefixes) and
    sibling links written as `<name>.md` or `./<name>.md` when that file exists
    under POSTS_DIR. External URLs and non-post .md files are left unchanged.
    """
    if not path:
        return path
    if path.startswith(('http://', 'https://', '//')):
        return path
    # posts/foo.md, ./posts/foo.md, ../posts/foo.md, /posts/foo.md, /hanalice/posts/foo.md
    if re.search(r'(?:^|/)posts/[^/]+\.md$', path, flags=re.IGNORECASE):
        return re.sub(r'\.md$', '.html', path, flags=re.IGNORECASE)
    name = _sibling_post_md_name(path)
    if name and os.path.isfile(os.path.join(POSTS_DIR, name)):
        stem = os.path.splitext(name)[0]
        return f'posts/{stem}.html'
    # After _rewrite_relative_urls, a missed sibling link becomes /hanalice/<name>.md
    prefixed = re.fullmatch(
        rf'(?:{re.escape(BASE_PATH)})?/([^/]+\.md)',
        path,
        flags=re.IGNORECASE,
    )
    if prefixed:
        name = prefixed.group(1)
        if os.path.isfile(os.path.join(POSTS_DIR, name)):
            stem = os.path.splitext(name)[0]
            if path.startswith(BASE_PATH + '/'):
                return f'{BASE_PATH}/posts/{stem}.html'
            return f'/posts/{stem}.html'
    return path


def _rewrite_post_md_links_in_markdown(text):
    """Rewrite markdown links to posts/*.md → .html before HTML conversion."""

    def repl(match):
        url = match.group(1)
        m = re.match(r'^([^?#]*)(.*)$', url)
        path, rest = m.group(1), m.group(2)
        new_path = _rewrite_internal_post_md_path(path)
        if new_path != path:
            return f']({new_path}{rest})'
        return match.group(0)

    return re.sub(r'\]\(([^)]+)\)', repl, text)


def _rewrite_post_md_links(fragment):
    """Rewrite hrefs that point at posts/*.md to .html for GitHub Pages."""

    def repl(match):
        attr = match.group(1)
        quote = match.group(2)
        url = match.group(3)
        if not url:
            return match.group(0)
        m = re.match(r'^([^?#]*)(.*)$', url)
        path, rest = m.group(1), m.group(2)
        new_path = _rewrite_internal_post_md_path(path)
        if new_path != path:
            return f'{attr}={quote}{new_path}{rest}{quote}'
        return match.group(0)

    return re.sub(
        r'''\b(href)=(["'])([^"']+)\2''',
        repl,
        fragment,
        flags=re.IGNORECASE,
    )


def _tag_filename(tag):
    """Filesystem name for a tag page; matches tags/<Tag>.md naming."""
    return f'{tag}.html'


def _tag_href(tag):
    """Root-relative href for a tag page (URL-encode the tag segment)."""
    return _href(f'tags/{quote(tag, safe="-_.")}.html')


def _nav_html(nav_active=None):
    home = html.escape(_href(''))
    posts = html.escape(_href(''))
    tags = html.escape(_href('tags/'))
    github = 'https://github.com/hanalice/hanalice'

    def cls(name):
        return ' class="active"' if nav_active == name else ''

    return (
        '<header class="site-header">\n'
        '  <nav class="site-nav" aria-label="Primary">\n'
        f'    <a class="site-title" href="{home}">{html.escape(SITE_BRAND)}</a>\n'
        '    <ul class="nav-links">\n'
        f'      <li><a href="{posts}"{cls("posts")}>Posts</a></li>\n'
        f'      <li><a href="{tags}"{cls("tags")}>Tags</a></li>\n'
        f'      <li><a href="{github}" rel="noopener noreferrer" target="_blank">GitHub</a></li>\n'
        '    </ul>\n'
        '  </nav>\n'
        '</header>'
    )


def _page_shell(
    title,
    description,
    canonical,
    body_html,
    extra_head='',
    og_type='website',
    nav_active=None,
    extra_body_end='',
    main_class='site-main',
    body_class='',
):
    esc_title = html.escape(title)
    esc_desc = html.escape(description)
    esc_canon = html.escape(canonical)
    og_type = html.escape(og_type)
    css_href = html.escape(_href('assets/site.css'))
    home_href = html.escape(_href(''))
    tags_href = html.escape(_href('tags/'))
    body_attr = (
        f' class="{html.escape(body_class, quote=True)}"' if body_class else ''
    )
    parts = [
        '<!DOCTYPE html>',
        '<html lang="zh-CN">',
        '<head>',
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        '<meta name="google-site-verification" content="lzvulNOvVlgCNlqHLDxDMUCxU6OFoetuDHLuM8kzum0">',
        f'<title>{esc_title}</title>',
        f'<meta name="description" content="{esc_desc}">',
        f'<link rel="canonical" href="{esc_canon}">',
        f'<meta property="og:title" content="{esc_title}">',
        f'<meta property="og:description" content="{esc_desc}">',
        f'<meta property="og:url" content="{esc_canon}">',
        f'<meta property="og:type" content="{og_type}">',
        f'<meta property="og:site_name" content="{html.escape(SITE_TITLE)}">',
        f'<link rel="stylesheet" href="{css_href}">',
        extra_head,
        '</head>',
        f'<body{body_attr}>',
        _nav_html(nav_active=nav_active),
        f'<main class="{html.escape(main_class, quote=True)}">',
        body_html,
        '</main>',
        '<footer class="site-footer">',
        f'  <p><a href="{home_href}">Home</a> &middot; <a href="{tags_href}">Tags</a> &middot; <a href="https://github.com/hanalice/hanalice">GitHub</a></p>',
        _site_views_footer_html(),
        '</footer>',
        extra_body_end,
        _goatcounter_snippet(),
        '</body>',
        '</html>',
        '',
    ]
    return '\n'.join(parts)


_SITE_CSS = '/* Reading-first theme for GitHub Pages */\n:root {\n  --bg: #f5f5f7;\n  --fg: #1d1d1f;\n  --muted: #5c5c62;\n  --border: rgba(0, 0, 0, 0.08);\n  --link: #0066cc;\n  --link-hover: #0055b3;\n  --code-bg: #e8e8ed;\n  --chip-bg: #e8e8ed;\n  --chip-active: #1d1d1f;\n  --chip-active-fg: #f5f5f7;\n  --card: #ffffff;\n  --max: 980px;\n  --measure: 72ch;\n  --toc-width: clamp(14rem, 22vw, 18rem);\n  --toc-gap: clamp(1.25rem, 2vw, 2rem);\n  --max-with-toc: min(100%, calc(var(--measure) + var(--toc-width) + var(--toc-gap) + 3rem));\n  --radius: 12px;\n  --radius-sm: 9800px;\n}\n* { box-sizing: border-box; }\nhtml { font-size: 100%; -webkit-text-size-adjust: 100%; }\nbody {\n  margin: 0;\n  font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", "Segoe UI", sans-serif;\n  font-size: 1rem;\n  line-height: 1.5;\n  letter-spacing: 0;\n  color: var(--fg);\n  background: var(--bg);\n  min-height: 100vh;\n}\na {\n  color: var(--link);\n  text-decoration: none;\n}\na:hover { color: var(--link-hover); text-decoration: underline; }\n.site-header {\n  position: sticky;\n  top: 0;\n  z-index: 50;\n  backdrop-filter: saturate(180%) blur(20px);\n  -webkit-backdrop-filter: saturate(180%) blur(20px);\n  background: rgba(245, 245, 247, 0.86);\n  border-bottom: 1px solid var(--border);\n}\n.site-nav {\n  max-width: var(--max);\n  margin: 0 auto;\n  padding: 0.85rem 1.5rem;\n  display: flex;\n  align-items: center;\n  justify-content: space-between;\n  gap: 1rem;\n}\n.site-title {\n  font-weight: 600;\n  font-size: 1.05rem;\n  letter-spacing: -0.03em;\n  color: var(--fg);\n  text-decoration: none;\n}\n.site-title:hover { color: var(--fg); text-decoration: none; opacity: 0.8; }\n.nav-links {\n  list-style: none;\n  margin: 0;\n  padding: 0;\n  display: flex;\n  align-items: center;\n  gap: 1.25rem;\n  font-size: 0.9rem;\n}\n.nav-links a {\n  color: var(--muted);\n  text-decoration: none;\n  font-weight: 400;\n}\n.nav-links a:hover,\n.nav-links a.active {\n  color: var(--fg);\n  text-decoration: none;\n}\n.site-main {\n  max-width: var(--max);\n  margin: 0 auto;\n  padding: 2.5rem 1.5rem 3.5rem;\n}\n.site-footer {\n  max-width: var(--max);\n  margin: 0 auto;\n  padding: 1.5rem 1.5rem 2.5rem;\n  border-top: 1px solid var(--border);\n  color: var(--muted);\n  font-size: 0.85rem;\n}\n.site-footer a { color: var(--muted); }\n.site-footer a:hover { color: var(--fg); }\n.site-footer .site-views { margin: 0.65rem 0 0; font-variant-numeric: tabular-nums; }\n.page-title {\n  margin: 0 0 0.35rem;\n  font-size: clamp(2rem, 4.5vw, 2.75rem);\n  font-weight: 700;\n  letter-spacing: -0.045em;\n  line-height: 1.1;\n}\n.page-sub {\n  margin: 0 0 2rem;\n  color: var(--muted);\n  font-size: 1.05rem;\n}\nh1.page-title--index {\n  margin: 0 0 1rem;\n  font-size: 1.5rem;\n  font-weight: 650;\n  letter-spacing: -0.03em;\n  line-height: 1.2;\n}\nh1.page-title--index:has(+ .page-sub) { margin-bottom: 0.35rem; }\n.tag-filters {\n  display: flex;\n  flex-wrap: wrap;\n  gap: 0.5rem;\n  margin: 0 0 1.75rem;\n  padding: 0 0 1.5rem;\n  border-bottom: 1px solid var(--border);\n}\n.tag-chip {\n  display: inline-flex;\n  align-items: center;\n  gap: 0.25rem;\n  padding: 0.35rem 0.85rem;\n  border-radius: var(--radius-sm);\n  border: none;\n  background: var(--chip-bg);\n  color: var(--fg);\n  font: inherit;\n  font-size: 0.8rem;\n  font-weight: 500;\n  letter-spacing: -0.01em;\n  cursor: pointer;\n  text-decoration: none;\n  transition: background 0.15s ease, color 0.15s ease;\n}\na.tag-chip:hover { text-decoration: none; color: var(--fg); background: #dcdce0; }\nbutton.tag-chip:hover { background: #dcdce0; }\n.tag-chip.active,\n.tag-chip[aria-pressed="true"] {\n  background: var(--chip-active);\n  color: var(--chip-active-fg);\n}\n.tag-chip .count {\n  color: inherit;\n  opacity: 0.65;\n  font-variant-numeric: tabular-nums;\n}\n.post-list {\n  list-style: none;\n  padding: 0;\n  margin: 0;\n  display: flex;\n  flex-direction: column;\n  gap: 0.75rem;\n}\n.post-list > li {\n  background: var(--card);\n  border: 1px solid var(--border);\n  border-radius: var(--radius);\n  padding: 1.1rem 1.25rem;\n  transition: box-shadow 0.15s ease, border-color 0.15s ease;\n}\n.post-list > li:hover {\n  border-color: rgba(0, 0, 0, 0.12);\n  box-shadow: 0 4px 16px rgba(0, 0, 0, 0.04);\n}\n.post-list > li.hidden { display: none; }\n.post-row {\n  display: flex;\n  flex-wrap: wrap;\n  align-items: baseline;\n  gap: 0.35rem 0.85rem;\n}\n.post-card {\n  display: flex;\n  flex-direction: column;\n  gap: 0.35rem;\n}\n.post-meta-line {\n  margin: 0;\n}\n.post-list .date {\n  color: var(--muted);\n  font-size: 0.85rem;\n  font-variant-numeric: tabular-nums;\n}\n.post-list .post-title {\n  font-weight: 600;\n  font-size: 1.05rem;\n  letter-spacing: -0.02em;\n  color: var(--fg);\n  text-decoration: none;\n  line-height: 1.3;\n}\n.post-list .post-title:hover { color: var(--link); text-decoration: none; }\n.post-desc {\n  margin: 0.1rem 0 0.2rem;\n  color: var(--muted);\n  font-size: 0.92rem;\n  line-height: 1.45;\n  display: -webkit-box;\n  -webkit-box-orient: vertical;\n  -webkit-line-clamp: 3;\n  line-clamp: 3;\n  overflow: hidden;\n}\n.post-list .post-tags {\n  display: flex;\n  flex-wrap: wrap;\n  gap: 0.35rem;\n  width: 100%;\n  margin-top: 0.35rem;\n}\n.post-list .post-tags .tag-chip {\n  font-size: 0.72rem;\n  padding: 0.22rem 0.65rem;\n}\n.post-list .post-tags .tag-more {\n  font-size: 0.72rem;\n  color: var(--muted);\n  padding: 0.22rem 0.35rem;\n  text-decoration: none;\n  align-self: center;\n}\na.tag-more:hover { color: var(--fg); text-decoration: none; }\na.tag-chip-more { font-weight: 600; }\n.empty-filter {\n  display: none;\n  color: var(--muted);\n  padding: 1.5rem 0;\n}\n.empty-filter.visible { display: block; }\n.post-layout {\n  display: flex;\n  flex-direction: column;\n  gap: 1.25rem;\n}\n.post-layout > article {\n  max-width: var(--measure);\n  width: 100%;\n  min-width: 0;\n}\narticle {\n  max-width: var(--measure);\n}\narticle h1.page-title,\narticle > h1 {\n  margin-top: 0;\n  font-size: clamp(1.5rem, 2.8vw, 1.875rem);\n  font-weight: 700;\n  letter-spacing: -0.02em;\n  line-height: 1.25;\n}\n.back-top {\n  margin: 0 0 0.85rem;\n  font-size: 0.9rem;\n}\n.back-top a { color: var(--muted); text-decoration: none; }\n.back-top a:hover { color: var(--fg); text-decoration: none; }\n.post-meta {\n  color: var(--muted);\n  font-size: 0.95rem;\n  margin: 0.5rem 0 1.75rem;\n  display: flex;\n  flex-wrap: wrap;\n  align-items: center;\n  gap: 0.5rem 0.75rem;\n}\n.post-meta .reading-time::before {\n  content: "·";\n  margin-right: 0.5rem;\n  color: var(--muted);\n}\n.toc {\n  font-size: 0.88rem;\n  color: var(--muted);\n  background: var(--card);\n  border: 1px solid var(--border);\n  border-radius: var(--radius);\n  padding: 1rem 1.1rem;\n}\n.toc-title {\n  margin: 0 0 0.65rem;\n  font-size: 0.78rem;\n  font-weight: 600;\n  letter-spacing: 0.04em;\n  text-transform: uppercase;\n  color: var(--muted);\n}\n.toc-list {\n  list-style: none;\n  margin: 0;\n  padding: 0;\n  display: flex;\n  flex-direction: column;\n  gap: 0.35rem;\n}\n.toc-list a {\n  color: var(--muted);\n  text-decoration: none;\n  display: block;\n  line-height: 1.35;\n  border-left: 2px solid transparent;\n  padding-left: 0.55rem;\n  margin-left: -0.15rem;\n}\n.toc-list a:hover,\n.toc-list a.active {\n  color: var(--fg);\n  text-decoration: none;\n  border-left-color: var(--fg);\n}\n.toc-h3 a {\n  padding-left: 1.15rem;\n  font-size: 0.84rem;\n}\n.site-main--with-toc {\n  max-width: var(--max-with-toc);\n}\n.has-toc-layout .site-nav,\n.has-toc-layout .site-footer {\n  max-width: var(--max-with-toc);\n}\n@media (min-width: 960px) {\n  .post-layout.has-toc {\n    display: grid;\n    grid-template-columns: minmax(0, 1fr) var(--toc-width);\n    gap: var(--toc-gap);\n    align-items: start;\n  }\n  .post-layout.has-toc > article,\n  .post-layout.has-toc .prose {\n    max-width: var(--measure);\n  }\n  .post-layout.has-toc > .toc {\n    position: sticky;\n    top: 5rem;\n    max-height: calc(100vh - 6rem);\n    overflow-y: auto;\n    align-self: start;\n  }\n}\n@media (max-width: 959px) {\n  .post-layout.has-toc > .toc {\n    order: -1;\n    max-height: 14rem;\n    overflow-y: auto;\n  }\n}\n.post-meta .tags,\n.tags {\n  list-style: none;\n  margin: 0;\n  padding: 0;\n  display: flex;\n  flex-wrap: wrap;\n  gap: 0.35rem;\n}\n.tags li { display: inline; }\n.prose {\n  max-width: var(--measure);\n  line-height: 1.8;\n}\n@media (max-width: 959px) {\n  article,\n  .post-layout > article,\n  .prose {\n    max-width: none;\n  }\n}\n.prose h2, .prose h3 {\n  letter-spacing: -0.02em;\n  margin-top: 2rem;\n  line-height: 1.35;\n}\n.prose p { margin: 1rem 0; }\npre, code {\n  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;\n  font-size: 0.88em;\n}\ncode {\n  background: var(--code-bg);\n  padding: 0.12em 0.4em;\n  border-radius: 6px;\n}\npre {\n  background: var(--code-bg);\n  padding: 1.1rem 1.2rem;\n  overflow-x: auto;\n  max-width: 100%;\n  border-radius: 10px;\n  border: 1px solid var(--border);\n}\npre code { background: none; padding: 0; }\ntable {\n  border-collapse: collapse;\n  width: 100%;\n  max-width: 100%;\n  margin: 1rem 0;\n  display: block;\n  overflow-x: auto;\n}\nth, td { border: 1px solid var(--border); padding: 0.45rem 0.65rem; text-align: left; }\nimg { max-width: 100%; height: auto; border-radius: 8px; }\n.back { margin-top: 2.5rem; padding-top: 1.5rem; border-top: 1px solid var(--border); }\n.tag-cloud {\n  display: flex;\n  flex-wrap: wrap;\n  gap: 0.55rem;\n  margin: 0;\n  padding: 0;\n  list-style: none;\n}\n@media (prefers-color-scheme: dark) {\n  :root {\n    --bg: #1c1c1e;\n    --fg: #e8e8ed;\n    --muted: #b0b0b5;\n    --border: rgba(255, 255, 255, 0.12);\n    --link: #64b5ff;\n    --link-hover: #8ac4ff;\n    --code-bg: #2c2c2e;\n    --chip-bg: #2c2c2e;\n    --chip-active: #e8e8ed;\n    --chip-active-fg: #1c1c1e;\n    --card: #2c2c2e;\n  }\n  .site-header {\n    background: rgba(28, 28, 30, 0.86);\n  }\n  a.tag-chip:hover,\n  button.tag-chip:hover { background: #2c2c2e; }\n  .post-list > li:hover {\n    border-color: rgba(255, 255, 255, 0.18);\n    box-shadow: 0 4px 16px rgba(0, 0, 0, 0.35);\n  }\n}\npre code.language-mermaid { display: block; }\n.giscus { margin-top: 2.5rem; }\n'


def _write_site_css():
    css_dir = os.path.join(PUBLIC_DIR, 'assets')
    os.makedirs(css_dir, exist_ok=True)
    path = os.path.join(css_dir, 'site.css')
    with open(path, 'w', encoding='utf-8') as f:
        f.write(_SITE_CSS)
        f.write(_MERMAID_ZOOM_CSS)
    return path


def _copy_assets():
    """Copy repo assets/ into public/assets/ (merge; keep site.css)."""
    if not os.path.isdir(ASSETS_DIR):
        return
    dest = os.path.join(PUBLIC_DIR, 'assets')
    os.makedirs(dest, exist_ok=True)
    for name in os.listdir(ASSETS_DIR):
        src = os.path.join(ASSETS_DIR, name)
        dst = os.path.join(dest, name)
        if os.path.isdir(src):
            if os.path.exists(dst):
                shutil.rmtree(dst)
            shutil.copytree(src, dst)
        elif os.path.isfile(src):
            shutil.copy2(src, dst)
    print(f"Copied {ASSETS_DIR} → {dest}")


def _post_tag_chips_html(tags, max_visible=None, overflow_href=None):
    """Render tag chips; optionally cap visible chips and show +N overflow."""
    tags = list(tags)
    visible = tags if max_visible is None else tags[:max_visible]
    parts = []
    for t in visible:
        label = html.escape(t)
        href = html.escape(_tag_href(t))
        parts.append(f'<a class="tag-chip" href="{href}" data-tag="{label}">#{label}</a>')
    if max_visible is not None and len(tags) > max_visible:
        n = len(tags) - max_visible
        label = f'+{n}'
        if overflow_href:
            oh = html.escape(overflow_href)
            parts.append(f'<a class="tag-more" href="{oh}">{label}</a>')
        else:
            parts.append(f'<span class="tag-more">{label}</span>')
    return ''.join(parts)



_FILTER_SCRIPT = "<script>\n(function () {\n  var chips = document.querySelectorAll('.tag-filters [data-filter]');\n  var items = document.querySelectorAll('.post-list > li[data-tags]');\n  var empty = document.getElementById('filter-empty');\n  function setFilter(tag) {\n    var shown = 0;\n    items.forEach(function (li) {\n      var tags = (li.getAttribute('data-tags') || '').split(/\\s+/).filter(Boolean);\n      var match = !tag || tag === 'all' || tags.indexOf(tag) !== -1;\n      li.classList.toggle('hidden', !match);\n      if (match) shown++;\n    });\n    chips.forEach(function (c) {\n      var active = c.getAttribute('data-filter') === (tag || 'all');\n      c.classList.toggle('active', active);\n      c.setAttribute('aria-pressed', active ? 'true' : 'false');\n    });\n    if (empty) empty.classList.toggle('visible', shown === 0);\n  }\n  chips.forEach(function (chip) {\n    chip.addEventListener('click', function () {\n      setFilter(chip.getAttribute('data-filter') || 'all');\n    });\n  });\n})();\n</script>"


def _filter_script():
    return _FILTER_SCRIPT


MERMAID_CDN = 'https://cdn.jsdelivr.net/npm/mermaid@11.6.0/dist/mermaid.min.js'

# 正文内用 wrapper scale 适配栏宽（不用 SVG height:auto，以免拆散 foreignObject）。
_MERMAID_ZOOM_CSS = """
.prose pre:has(code.language-mermaid),
.prose .mermaid-host {
  cursor: zoom-in;
  overflow: hidden;
  overflow-x: hidden;
}
.prose .mermaid-inline-zoom {
  display: inline-block;
  transform-origin: 0 0;
}
.prose code.language-mermaid svg,
.prose .mermaid svg {
  display: block;
  max-width: none;
}
.mermaid-lightbox {
  position: fixed;
  inset: 0;
  z-index: 1000;
  background: rgba(0, 0, 0, 0.92);
  display: flex;
  flex-direction: column;
}
.mermaid-lightbox__toolbar {
  flex: 0 0 auto;
  display: flex;
  justify-content: flex-end;
  padding: 0.75rem 1rem;
}
.mermaid-lightbox__close {
  border: none;
  background: rgba(255, 255, 255, 0.12);
  color: #f5f5f7;
  font: inherit;
  font-size: 0.9rem;
  padding: 0.4rem 0.85rem;
  border-radius: 8px;
  cursor: pointer;
}
.mermaid-lightbox__close:hover { background: rgba(255, 255, 255, 0.22); }
.mermaid-lightbox__stage {
  flex: 1 1 auto;
  min-height: 0;
  overflow: hidden;
  cursor: grab;
  touch-action: none;
}
.mermaid-lightbox__stage:active { cursor: grabbing; }
.mermaid-lightbox__zoom {
  display: inline-block;
  transform-origin: 0 0;
  will-change: transform;
}
.mermaid-lightbox__zoom svg {
  display: block;
  max-width: none !important;
}
"""

_MERMAID_BOOT_SCRIPT = """<script>
(function () {
  if (typeof mermaid === "undefined") return;
  var dark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
  mermaid.initialize({
    startOnLoad: false,
    theme: dark ? "dark" : "default",
    flowchart: { useMaxWidth: false },
    sequence: { useMaxWidth: false },
    class: { useMaxWidth: false },
    state: { useMaxWidth: false }
  });
  var ran = mermaid.run({ querySelector: "code.language-mermaid, .mermaid" });
  if (ran && typeof ran.then === "function") {
    ran.then(bindMermaidZoom).catch(bindMermaidZoom);
  } else {
    bindMermaidZoom();
  }

  function bindMermaidZoom() {
    var nodes = document.querySelectorAll("code.language-mermaid, .mermaid");
    nodes.forEach(function (el) {
      var host = el.closest("pre") || el;
      if (host.getAttribute("data-mermaid-zoom") === "1") return;
      host.setAttribute("data-mermaid-zoom", "1");
      host.classList.add("mermaid-host");
      host.setAttribute("tabindex", "0");
      host.setAttribute("role", "button");
      host.setAttribute("aria-label", "放大查看图表");
      host.addEventListener("click", function (ev) {
        if (ev.target.closest("a")) return;
        openMermaidLightbox(host);
      });
      host.addEventListener("keydown", function (ev) {
        if (ev.key === "Enter" || ev.key === " ") {
          ev.preventDefault();
          openMermaidLightbox(host);
        }
      });
      fitInline(host);
    });
    window.addEventListener("resize", function () {
      document.querySelectorAll(".mermaid-host").forEach(fitInline);
    });
  }

  function fitInline(host) {
    var svg = host.querySelector("svg");
    if (!svg) return;
    var size = pinSvgPixelSize(svg);
    var wrap = svg.parentElement;
    if (!wrap || !wrap.classList.contains("mermaid-inline-zoom")) {
      wrap = document.createElement("div");
      wrap.className = "mermaid-inline-zoom";
      svg.parentNode.insertBefore(wrap, svg);
      wrap.appendChild(svg);
    }
    var cs = window.getComputedStyle(host);
    var padX = (parseFloat(cs.paddingLeft) || 0) + (parseFloat(cs.paddingRight) || 0);
    var padY = (parseFloat(cs.paddingTop) || 0) + (parseFloat(cs.paddingBottom) || 0);
    var avail = host.clientWidth - padX;
    var s = Math.min(1, avail / size.w);
    if (!isFinite(s) || s <= 0) s = 1;
    wrap.style.transform = "scale(" + s + ")";
    host.style.height = (size.h * s + padY) + "px";
  }

  function pinSvgPixelSize(svg) {
    svg.style.maxWidth = "none";
    svg.style.width = "";
    svg.style.height = "";
    var vb = (svg.getAttribute("viewBox") || "").trim().split(/[\\s,]+/).map(Number);
    var w = 0, h = 0;
    if (vb.length === 4 && vb[2] > 0 && vb[3] > 0) {
      w = vb[2];
      h = vb[3];
    } else {
      w = parseFloat(svg.getAttribute("width")) || svg.clientWidth || 1;
      h = parseFloat(svg.getAttribute("height")) || svg.clientHeight || 1;
    }
    svg.setAttribute("width", String(w));
    svg.setAttribute("height", String(h));
    svg.style.width = w + "px";
    svg.style.height = h + "px";
    return { w: w, h: h };
  }

  function openMermaidLightbox(host) {
    var svg = host.querySelector("svg");
    if (!svg) return;
    var home = svg.parentNode;
    var next = svg.nextSibling;
    var prevWidth = svg.getAttribute("width");
    var prevHeight = svg.getAttribute("height");
    var prevStyle = svg.getAttribute("style");
    var overlay = document.createElement("div");
    overlay.className = "mermaid-lightbox";
    overlay.setAttribute("role", "dialog");
    overlay.setAttribute("aria-modal", "true");
    overlay.setAttribute("aria-label", "图表预览");
    var toolbar = document.createElement("div");
    toolbar.className = "mermaid-lightbox__toolbar";
    var closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "mermaid-lightbox__close";
    closeBtn.textContent = "关闭";
    toolbar.appendChild(closeBtn);
    var stage = document.createElement("div");
    stage.className = "mermaid-lightbox__stage";
    pinSvgPixelSize(svg);
    var layer = document.createElement("div");
    layer.className = "mermaid-lightbox__zoom";
    layer.appendChild(svg);
    stage.appendChild(layer);
    overlay.appendChild(toolbar);
    overlay.appendChild(stage);
    document.body.appendChild(overlay);
    document.body.style.overflow = "hidden";

    var scale = 1, x = 0, y = 0, dragging = false, px = 0, py = 0;

    function apply() {
      layer.style.transform = "translate(" + x + "px," + y + "px) scale(" + scale + ")";
    }

    function fit() {
      var sb = stage.getBoundingClientRect();
      var size = pinSvgPixelSize(svg);
      var pad = 48;
      var nextScale = Math.min((sb.width - pad) / size.w, (sb.height - pad) / size.h);
      if (!isFinite(nextScale) || nextScale <= 0) nextScale = 1;
      scale = Math.min(nextScale, 1.5);
      x = (sb.width - size.w * scale) / 2;
      y = (sb.height - size.h * scale) / 2;
      apply();
    }

    function close() {
      layer.style.transform = "";
      if (prevWidth == null) svg.removeAttribute("width"); else svg.setAttribute("width", prevWidth);
      if (prevHeight == null) svg.removeAttribute("height"); else svg.setAttribute("height", prevHeight);
      if (prevStyle == null) svg.removeAttribute("style"); else svg.setAttribute("style", prevStyle);
      if (next && next.parentNode === home) home.insertBefore(svg, next);
      else home.appendChild(svg);
      overlay.remove();
      document.body.style.overflow = "";
      document.removeEventListener("keydown", onKey);
      fitInline(host);
    }

    function onKey(ev) {
      if (ev.key === "Escape") close();
    }

    document.addEventListener("keydown", onKey);
    closeBtn.addEventListener("click", close);
    stage.addEventListener("wheel", function (ev) {
      ev.preventDefault();
      var rect = stage.getBoundingClientRect();
      var mx = ev.clientX - rect.left;
      var my = ev.clientY - rect.top;
      var next = scale * (ev.deltaY > 0 ? 0.9 : 1.1);
      next = Math.min(8, Math.max(0.15, next));
      x = mx - (mx - x) * (next / scale);
      y = my - (my - y) * (next / scale);
      scale = next;
      apply();
    }, { passive: false });
    stage.addEventListener("pointerdown", function (ev) {
      dragging = true;
      px = ev.clientX;
      py = ev.clientY;
      try { stage.setPointerCapture(ev.pointerId); } catch (err) {}
    });
    stage.addEventListener("pointermove", function (ev) {
      if (!dragging) return;
      x += ev.clientX - px;
      y += ev.clientY - py;
      px = ev.clientX;
      py = ev.clientY;
      apply();
    });
    stage.addEventListener("pointerup", function () { dragging = false; });
    stage.addEventListener("pointercancel", function () { dragging = false; });
    requestAnimationFrame(fit);
  }
})();
</script>"""


def _content_has_mermaid(body_md, content_html=''):
    """True if markdown/HTML contains a mermaid fence or language-mermaid block."""
    if body_md and re.search(r'^```\s*mermaid\b', body_md, flags=re.MULTILINE | re.IGNORECASE):
        return True
    if content_html:
        if 'language-mermaid' in content_html:
            return True
        if re.search(r'class=["\']mermaid["\']', content_html):
            return True
    return False


def _mermaid_assets():
    """Return (extra_head, extra_body_end) snippets to load mermaid.js and zoom lightbox."""
    head = (
        f'<link rel="preconnect" href="https://cdn.jsdelivr.net" crossorigin>'
    )
    body = f'<script src="{MERMAID_CDN}"></script>\n' + _MERMAID_BOOT_SCRIPT
    return head, body


def _render_index(posts, all_tags):
    filter_chips = [
        '<button type="button" class="tag-chip active" data-filter="all" aria-pressed="true">All</button>'
    ]
    # Top N by post count (name as tiebreaker); remaining tags live on /tags/
    top_tags = sorted(
        all_tags.items(), key=lambda x: (-x[1], x[0].lower())
    )[:TOP_TAG_FILTERS]
    for tag, count in top_tags:
        esc = html.escape(tag)
        filter_chips.append(
            f'<button type="button" class="tag-chip" data-filter="{esc}" aria-pressed="false">'
            f'{esc} <span class="count">({count})</span></button>'
        )
    more_href = html.escape(_href('tags/'))
    filter_chips.append(
        f'<a class="tag-chip tag-chip-more" href="{more_href}">更多</a>'
    )
    filters = (
        '<div class="tag-filters" role="group" aria-label="Filter by tag">\n'
        + '\n'.join(filter_chips)
        + '\n</div>'
    )

    items = []
    for p in posts:
        href = html.escape(_href(f"posts/{p['basename']}.html"))
        title = html.escape(p['title'])
        date = html.escape(p['date'])
        mins = _estimate_reading_minutes(p.get('body', ''))
        meta_line = html.escape(f'{p["date"]} · {mins} 分钟阅读')
        desc = html.escape(p.get('description') or '')
        desc_html = f'<p class="post-desc">{desc}</p>' if desc else ''
        data_tags = html.escape(' '.join(p['tags']))
        chips = _post_tag_chips_html(
            p['tags'],
            max_visible=MAX_CARD_TAGS,
            overflow_href=_href(f"posts/{p['basename']}.html"),
        )
        tags_row = f'<div class="post-tags">{chips}</div>' if chips else ''
        items.append(
            f'<li data-tags="{data_tags}">'
            f'<div class="post-card">'
            f'<div class="post-meta-line"><span class="date">{meta_line}</span></div>'
            f'<a class="post-title" href="{href}">{title}</a>'
            f'{desc_html}'
            f'{tags_row}'
            f'</div></li>'
        )
    if items:
        listing = (
            '<ul class="post-list">\n'
            + '\n'.join(items)
            + '\n</ul>\n'
            '<p id="filter-empty" class="empty-filter">No posts match this tag.</p>'
        )
    else:
        listing = '<p>No posts yet.</p>'
    body = (
        '<h1 class="page-title page-title--index">Posts</h1>\n'
        f'{filters}\n{listing}'
    )
    return _page_shell(
        title=SITE_TITLE,
        description=SITE_DESCRIPTION,
        canonical=_site_url(''),
        body_html=body,
        nav_active='posts',
        extra_body_end=_filter_script() if items else '',
    )



def _giscus_html():
    """Comment thread for a post page. Mapping is the page pathname."""
    repo = html.escape(GISCUS_REPO, quote=True)
    repo_id = html.escape(GISCUS_REPO_ID, quote=True)
    category = html.escape(GISCUS_CATEGORY, quote=True)
    category_id = html.escape(GISCUS_CATEGORY_ID, quote=True)
    return (
        '<div class="giscus">\n'
        '<script src="https://giscus.app/client.js"\n'
        f'        data-repo="{repo}"\n'
        f'        data-repo-id="{repo_id}"\n'
        f'        data-category="{category}"\n'
        f'        data-category-id="{category_id}"\n'
        '        data-mapping="pathname"\n'
        '        data-strict="0"\n'
        '        data-reactions-enabled="1"\n'
        '        data-emit-metadata="0"\n'
        '        data-input-position="bottom"\n'
        '        data-theme="preferred_color_scheme"\n'
        '        data-lang="zh-CN"\n'
        '        data-loading="lazy"\n'
        '        crossorigin="anonymous"\n'
        '        async>\n'
        '</script>\n'
        '</div>'
    )


def _render_post(post):
    body = _rewrite_post_md_links_in_markdown(post['body'])
    content_html = _rewrite_post_md_links(
        _rewrite_relative_urls(_markdown_to_html(body))
    )
    content_html, toc_items = _inject_heading_ids_and_build_toc(content_html)
    toc = _toc_html(toc_items)
    tags_html = ''
    if post['tags']:
        tags_html = f'<div class="tags">{_post_tag_chips_html(post["tags"])}</div>'
    mins = _estimate_reading_minutes(post.get('body', ''))
    meta_time = (
        f'<time datetime="{html.escape(post["date"])}">'
        f'{html.escape(post["date"])}</time>'
        f'<span class="reading-time">{mins} 分钟阅读</span>'
    )
    back_top = (
        f'<p class="back-top"><a href="{html.escape(_href(""))}">'
        f'&larr; 返回文章列表</a></p>'
    )
    article = (
        f'<article>\n'
        f'{back_top}\n'
        f'<h1 class="page-title">{html.escape(post["title"])}</h1>\n'
        f'<div class="post-meta">{meta_time}{tags_html}</div>\n'
        f'<div class="prose">\n{content_html}\n</div>\n'
        f'{_giscus_html()}\n'
        f'<p class="back"><a href="{html.escape(_href(""))}">&larr; 返回文章列表</a></p>\n'
        f'</article>'
    )
    if toc:
        layout_cls = 'post-layout has-toc'
        # Article first in DOM (reading order); CSS grid places TOC on the right.
        body = f'<div class="{layout_cls}">\n{article}\n{toc}\n</div>'
        main_class = 'site-main site-main--with-toc'
    else:
        body = f'<div class="post-layout">\n{article}\n</div>'
        main_class = 'site-main'
    mermaid_bits = _mermaid_assets() if _content_has_mermaid(post['body'], content_html) else ('', '')
    extra_end = mermaid_bits[1]
    if toc:
        extra_end = (extra_end + '\n' if extra_end else '') + _TOC_SPY_SCRIPT
    return _page_shell(
        title=f'{post["title"]} · {SITE_TITLE}',
        description=post['description'] or SITE_DESCRIPTION,
        canonical=_site_url(f'posts/{post["basename"]}.html'),
        body_html=body,
        og_type='article',
        nav_active=None,
        extra_head=mermaid_bits[0],
        extra_body_end=extra_end,
        main_class=main_class,
        body_class='has-toc-layout' if toc else '',
    )


def _render_tags_index(all_tags):
    items = []
    for tag, count in sorted(all_tags.items(), key=lambda x: x[0].lower()):
        href = html.escape(_tag_href(tag))
        esc = html.escape(tag)
        items.append(
            f'<li><a class="tag-chip" href="{href}">#{esc} '
            f'<span class="count">({count})</span></a></li>'
        )
    if items:
        cloud = '<ul class="tag-cloud">\n' + '\n'.join(items) + '\n</ul>'
    else:
        cloud = '<p>No tags yet.</p>'
    body = (
        '<h1 class="page-title page-title--index">Tags</h1>\n'
        '<p class="page-sub">Browse posts by category</p>\n'
        f'{cloud}'
    )
    return _page_shell(
        title=f'Tags · {SITE_TITLE}',
        description=f'Tag index — {SITE_DESCRIPTION}',
        canonical=_site_url('tags/'),
        body_html=body,
        nav_active='tags',
    )


def _render_tag_page(tag, posts_for_tag, count):
    items = []
    for p in posts_for_tag:
        href = html.escape(_href(f"posts/{p['basename']}.html"))
        title = html.escape(p['title'])
        date = html.escape(p['date'])
        chips = _post_tag_chips_html(p['tags'])
        tags_row = f'<div class="post-tags">{chips}</div>' if chips else ''
        items.append(
            f'<li>'
            f'<div class="post-row">'
            f'<span class="date">{date}</span>'
            f'<a class="post-title" href="{href}">{title}</a>'
            f'{tags_row}'
            f'</div></li>'
        )
    listing = (
        '<ul class="post-list">\n' + '\n'.join(items) + '\n</ul>'
        if items
        else '<p>No posts.</p>'
    )
    esc_tag = html.escape(tag)
    plural = 's' if count != 1 else ''
    body = (
        f'<h1 class="page-title page-title--index">#{esc_tag}</h1>\n'
        f'<p class="page-sub">{count} post{plural} &middot; '
        f'<a href="{html.escape(_href("tags/"))}">All tags</a></p>\n'
        f'{listing}'
    )
    return _page_shell(
        title=f'#{tag} · {SITE_TITLE}',
        description=f'Posts tagged #{tag}',
        canonical=_site_url(f'tags/{quote(tag, safe="-_.")}.html'),
        body_html=body,
        nav_active='tags',
    )


def _write_sitemap(posts, all_tags):
    urls = [_site_url(''), _site_url('tags/')]
    for p in posts:
        urls.append(_site_url(f'posts/{p["basename"]}.html'))
    for tag in sorted(all_tags.keys()):
        urls.append(_site_url(f'tags/{quote(tag, safe="-_.")}.html'))
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ]
    for u in urls:
        lines.append('  <url>')
        lines.append(f'    <loc>{xml_escape(u)}</loc>')
        lines.append('  </url>')
    lines.append('</urlset>')
    lines.append('')
    path = os.path.join(PUBLIC_DIR, 'sitemap.xml')
    with open(path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines))
    return path


def _write_robots():
    sitemap = _site_url('sitemap.xml')
    content = (
        'User-agent: *\n'
        'Allow: /\n'
        '\n'
        f'Sitemap: {sitemap}\n'
    )
    path = os.path.join(PUBLIC_DIR, 'robots.txt')
    with open(path, 'w', encoding='utf-8') as f:
        f.write(content)
    return path


def export_static_site(posts, all_tags=None):
    """Build a minimal static site under public/ for GitHub Pages."""
    if all_tags is None:
        all_tags = {}
        for p in posts:
            for tag in p['tags']:
                all_tags[tag] = all_tags.get(tag, 0) + 1

    if os.path.isdir(PUBLIC_DIR):
        shutil.rmtree(PUBLIC_DIR)
    os.makedirs(os.path.join(PUBLIC_DIR, 'posts'), exist_ok=True)
    os.makedirs(os.path.join(PUBLIC_DIR, 'tags'), exist_ok=True)

    _write_site_css()
    _copy_assets()

    index_path = os.path.join(PUBLIC_DIR, 'index.html')
    with open(index_path, 'w', encoding='utf-8') as f:
        f.write(_render_index(posts, all_tags))

    for p in posts:
        out = os.path.join(PUBLIC_DIR, 'posts', f"{p['basename']}.html")
        with open(out, 'w', encoding='utf-8') as f:
            f.write(_render_post(p))

    tags_index = os.path.join(PUBLIC_DIR, 'tags', 'index.html')
    with open(tags_index, 'w', encoding='utf-8') as f:
        f.write(_render_tags_index(all_tags))

    for tag, count in all_tags.items():
        tag_posts = [p for p in posts if tag in p['tags']]
        tag_posts.sort(key=lambda x: x['date'], reverse=True)
        out = os.path.join(PUBLIC_DIR, 'tags', _tag_filename(tag))
        with open(out, 'w', encoding='utf-8') as f:
            f.write(_render_tag_page(tag, tag_posts, count))

    _write_sitemap(posts, all_tags)
    _write_robots()
    print(
        f"Exported static site to {PUBLIC_DIR}/ "
        f"({len(posts)} posts, {len(all_tags)} tags)"
    )


if __name__ == '__main__':
    all_posts = []
    if os.path.exists(POSTS_DIR):
        for f in os.listdir(POSTS_DIR):
            if f.endswith('.md'):
                post = parse_post(os.path.join(POSTS_DIR, f))
                if post is not None:
                    all_posts.append(post)

    all_posts.sort(key=lambda x: x['date'], reverse=True)

    all_tags = {}
    for p in all_posts:
        for tag in p['tags']:
            all_tags[tag] = all_tags.get(tag, 0) + 1

    generate_tag_pages(all_tags, all_posts)
    daily_mascot = rotate_mascot()
    update_readme(all_posts, all_tags, daily_mascot)
    export_static_site(all_posts, all_tags)
